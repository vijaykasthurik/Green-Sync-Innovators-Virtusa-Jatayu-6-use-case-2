"""Rolling back from the issue list: real issue list, real rule store, nothing replaced."""

from __future__ import annotations

import pytest

from src.api import admin
from src.api.storage import data_path
from src.rollout import service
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
    # A new installation: nothing was ever reported to the list the app registers at startup.
    r = c.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": 5, "reason": "go"})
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


def test_a_rule_that_reached_everyone_can_be_rolled_back_from_the_screen(bank, monkeypatch):  # noqa: F811
    c = bank
    monkeypatch.setenv(service.STAGE_SECONDS_VAR, "0")
    admin._EVENT_LOG.clear()
    start_shadow(c)
    for leg in ("compliance", "risk", "it"):
        sign(c, leg)
    login(c, "admin")
    for stage in (5, 25, 50, 100):
        for i in range(200 if stage == 5 else 60):
            decide(c, (4 + i % 20) * LAKH, customer_id=f"CUST-{i:06d}")
        decide(c, 6 * LAKH, user_id="user-1")
        r = c.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": stage, "reason": "go"})
        assert r.status_code == 200, r.text
    shown = sections(c)["rollout"]["value"]
    assert (shown["version"], shown["stage"], shown["can_roll_back"]) == (8, 100, True)
    assert shown["blocked_gates"] == {} and not shown["armed"]
    body = {"user_id": "user-1", "rule_id": RULE_ID, "rule_version": 8, "stage": 100,
            "severity": "critical", "description": "Collateral demanded"}  # fmt: skip
    assert c.post("/api/issues", json=body).status_code == 201
    assert sections(c)["rollout"]["value"]["armed"]
    r = c.post(f"/api/rollout/{shown['rule_id']}/rollback", json={"reason": "screen"})
    assert r.status_code == 200 and live() == 7
    d = sections(c)["rollout"]
    assert d["value"] is None and "no live version can be rolled back" in d["reason"]

    # Every change reached the event stream the screens listen to.
    sent = [e for e in admin._EVENT_LOG if e["type"].startswith("rollout.")]
    assert [(e["type"], e["version"], e["stage"], e["userCount"]) for e in sent] == [
        ("rollout.shadow_started", 8, 0, 0),
        ("rollout.stage_changed", 8, 5, 1),
        ("rollout.stage_changed", 8, 25, 2),
        ("rollout.stage_changed", 8, 50, 3),
        ("rollout.stage_changed", 8, 100, 5),
        ("rollout.rolled_back", 7, 100, 5),
    ]
    assert [e["rolledBackToVersion"] for e in sent] == [None] * 5 + [7]
    assert all(e["ruleId"] == RULE_ID and e["monitorState"] in ("green", "red", "unknown")
               for e in sent)  # fmt: skip


def test_a_refused_change_sends_no_event(rolling_out):
    c, _ = rolling_out
    admin._EVENT_LOG.clear()
    r = c.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": 25, "reason": "go"})
    assert r.status_code == 409 and not admin._EVENT_LOG
