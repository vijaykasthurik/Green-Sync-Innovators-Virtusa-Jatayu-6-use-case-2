"""The rollout, Gate 2 and monitor sections of the admin dashboard."""

from __future__ import annotations

import pytest

from src.api import lifecycle
from src.api.storage import data_path
from src.mockbank import seed
from src.rollout.lifecycle_store import supports_rollout
from src.store.rules import RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, connect_issue_desk
from tests.standin_rollout_store import make_store
from tests.test_api.conftest import PASSWORD, login
from tests.test_api.test_lifecycle_api import decide, draft


@pytest.fixture()
def bank(client):
    from src.api.users import add_user

    for role in ("compliance", "risk", "it"):
        add_user(f"{role}@bank.test", f"{role.title()} Person", role, PASSWORD)
    seed.import_baseline(RuleStore(data_path("rules.sqlite3")), actor="test")
    login(client, "analyst")
    draft(client)
    return client


def sections(c):
    r = c.get("/api/admin/dashboard")
    assert r.status_code == 200
    return r.json()


def sign(c, leg, **body):
    login(c, leg)
    r = c.post(f"/api/gate2/{RULE_ID}/8/sign", json={"leg": leg, "decision": "approve"} | body)
    assert r.status_code == 200, r.text


def start_shadow(c):
    login(c, "analyst")
    assert c.post(f"/api/backtest/{RULE_ID}/8").status_code == 200
    login(c, "admin")
    assert c.post(f"/api/shadow/{RULE_ID}/8/start").status_code == 200


def test_nothing_in_progress_is_a_reason_not_an_empty_value(bank):
    d = sections(bank)
    assert d["rollout"]["value"] is d["gate2"]["value"] is d["monitors"]["value"] is None
    assert "no rollout is in progress" in d["rollout"]["reason"]
    assert "no rule version is waiting for signatures" in d["gate2"]["reason"]


def test_a_draft_being_signed_is_shown(bank):
    sign(bank, "risk")
    gate = sections(bank)["gate2"]["value"]
    assert (gate["version"], gate["signed_roles"]) == (8, ["risk"])
    assert gate["required_roles"] == ["compliance", "risk", "it"]
    sign(bank, "it", decision="reject", reason="No", destination="authoring")
    gate = sections(bank)["gate2"]["value"]
    assert (gate["status"], gate["signed_roles"]) == ("rejected", ["risk"])


def test_a_shadow_candidate_is_shown_at_stage_zero_with_what_blocks_it(bank):
    start_shadow(bank)
    d = sections(bank)
    r = d["rollout"]["value"]
    assert (r["rule_id"], r["version"], r["stage"]) == (RULE_ID, 8, 0)
    assert not any(u["in_cohort"] for u in r["users"]) and len(r["users"]) == 5
    assert r["blocked_gates"]["25"] == "stage 5% must come before 25%"
    if not supports_rollout(RuleStore(data_path("rules.sqlite3"))):
        assert "does not support versioned rollout yet" in r["blocked_gates"]["5"]
    assert d["monitors"]["value"] is None and "start once" in d["monitors"]["reason"]


@pytest.mark.stub_dependency
def test_a_partial_rollout_is_shown_and_unknown_monitors_have_no_colour(bank, monkeypatch):
    bank.app.dependency_overrides[lifecycle.get_store] = lambda: make_store(
        data_path("rules.sqlite3")
    )
    connect_issue_desk(monkeypatch)
    start_shadow(bank)
    for leg in ("compliance", "risk", "it"):
        sign(bank, leg)
    login(bank, "admin")
    for i in range(200):
        decide(bank, (4 + i % 20) * LAKH, customer_id=f"CUST-{i:06d}")
    r = bank.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": 5, "reason": "go"})
    assert r.status_code == 200, r.text
    d = sections(bank)
    assert (d["rollout"]["value"]["stage"], d["gate2"]["value"]["status"]) == (5, "passed")
    assert [u["user_id"] for u in d["rollout"]["value"]["users"] if u["in_cohort"]] == ["user-1"]
    assert d["monitors"]["value"] is None and "cannot tell yet" in d["monitors"]["reason"]
    # One person's traffic is enough to count, and an open critical issue is red.
    desk = connect_issue_desk(monkeypatch, "ISS-0007")
    d = sections(bank)
    assert d["monitors"]["value"]["status"] == "red"
    assert "ISS-0007" in d["monitors"]["value"]["summary"] and d["rollout"]["value"]["armed"]
    assert desk["open"] == "ISS-0007"
