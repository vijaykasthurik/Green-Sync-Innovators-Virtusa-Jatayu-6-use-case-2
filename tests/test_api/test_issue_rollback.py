"""Rolling back from the issue list: real issue list, real rule store, nothing replaced."""

from __future__ import annotations

import pytest

from src.api.storage import data_path
from src.store.rules import RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID
from tests.test_api.conftest import login
from tests.test_api.test_admin_lifecycle import bank, sections, sign, start_shadow  # noqa: F401
from tests.test_api.test_lifecycle_api import decide


@pytest.fixture()
def rolling_out(bank):  # noqa: F811
    """Version 8 is live for 5%, and somebody reported a critical issue with it."""
    c = bank
    start_shadow(c)
    for leg in ("compliance", "risk", "it"):
        sign(c, leg)
    login(c, "admin")
    for i in range(200):
        decide(c, (4 + i % 20) * LAKH, customer_id=f"CUST-{i:06d}")
    body = {"user_id": "user-1", "rule_id": RULE_ID, "rule_version": 8, "stage": 5,
            "severity": "low", "description": "Wording"}  # fmt: skip
    # The gate reads the list that the app registers when it starts.
    stage = {"stage": 5, "reason": "go"}
    r = c.patch(f"/api/rollout/{RULE_ID}/stage", json=stage)
    assert r.status_code == 409 and "issue list unavailable" in r.json()["blocked_by"]
    assert c.post("/api/issues", json=body).status_code == 201
    r = c.patch(f"/api/rollout/{RULE_ID}/stage", json=stage)
    assert r.status_code == 200, r.text
    issue = c.post("/api/issues", json=body | {"severity": "critical"}).json()["issue_id"]
    return c, issue


def live():
    return RuleStore(data_path("rules.sqlite3")).get_live(RULE_ID).version


def roll_back(c, issue, actor):
    return c.patch(
        f"/api/issues/{issue}/action",
        json={"action": "roll_back", "reason": "Confirmed", "actor": actor},
    )


def me(c):
    return c.get("/api/auth/me").json()["user"]["id"]


def test_an_admin_rolls_back_from_the_issue(rolling_out):
    c, issue = rolling_out
    assert sections(c)["rollout"]["value"]["armed"] and live() == 8  # armed, not pulled
    admin = me(c)
    r = roll_back(c, issue, admin)
    assert (r.status_code, r.json()["status"]) == (200, "rolled_back"), r.text
    assert live() == 7
    store = RuleStore(data_path("rules.sqlite3"))
    last = store.list_audit(RULE_ID)[-1]
    assert (last["action"], last["actor"]) == ("rollout.rollback", admin)
    assert issue in last["detail"] and store.verify_audit_chain() == (True, None)


def test_a_rollback_that_is_refused_leaves_the_rule_and_the_issue_alone(rolling_out):
    c, issue = rolling_out
    assert roll_back(c, issue, "somebody-else").status_code == 403
    login(c, "analyst")
    assert roll_back(c, issue, me(c)).status_code == 403
    assert live() == 8
    login(c, "admin")
    assert c.get(f"/api/issues/{issue}").json()["status"] == "open"
