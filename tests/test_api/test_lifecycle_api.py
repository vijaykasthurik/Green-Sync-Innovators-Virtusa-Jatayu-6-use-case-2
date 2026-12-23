"""The rule lifecycle over HTTP: the demonstration path end to end, and the status codes."""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.api import lifecycle
from src.api.storage import data_path
from src.mockbank import seed
from src.rollout import service
from src.rollout.ledger import Ledger
from src.rollout.lifecycle_store import supports_rollout
from src.store.rules import RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, connect_issue_desk
from tests.standin_rollout_store import make_store
from tests.test_api.conftest import PASSWORD, login

CIRCULAR = "RBI-MSME-AMENDMENT-2026-8bc69adf"  # read by the recorded run the fixtures seed
QUOTE = "Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh"


@pytest.fixture()
def bank_client(client):
    from src.api.users import add_user

    for role in ("compliance", "risk", "it", "viewer"):
        add_user(f"{role}@bank.test", f"{role.title()} Person", role, PASSWORD)
    # The rollout operations are a stand-in until the rule store has them.
    client.app.dependency_overrides[lifecycle.get_store] = lambda: make_store(
        data_path("rules.sqlite3")
    )
    seed.import_baseline(RuleStore(data_path("rules.sqlite3")), actor="test")
    return client


def draft(c, version=8, **changes):
    body = {
        "version": version,
        "dsl": "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
        "THEN require_collateral = TRUE",
        "action": "require",
        "subject": "Collateral requirement for MSE credit facilities",
        "parent_version": 7,
        "source_circular": CIRCULAR,
        "source_quote": QUOTE,
    }
    r = c.post(f"/api/rules/{RULE_ID}/versions", json=body | changes)
    assert r.status_code == 201, r.text


def decide(c, amount, **who):
    r = c.post(
        "/api/mockbank/decide",
        json={"facility_amount": amount, "borrower_class": "MSE", "purpose": "business",
              "sector": "trade"} | (who or {"user_id": "user-1"}),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


def current(c, user):
    return c.get(f"/api/mockbank/user/{user}/current").json()["current"]


def stage(c, n):
    return c.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": n, "reason": "demo"})


@pytest.mark.stub_dependency
def test_the_demonstration_from_draft_to_rollback(bank_client, monkeypatch):
    desk = connect_issue_desk(monkeypatch)

    def raise_critical():
        desk["open"] = "ISS-0007"
        return desk["open"]

    run_demonstration(bank_client, monkeypatch, raise_critical)


def test_the_demonstration_with_the_real_store_and_issue_list(bank_client, monkeypatch):
    """No stand-ins. Skipped until both the rule store and the issue list are merged."""
    c = bank_client
    c.app.dependency_overrides.clear()
    if not supports_rollout(RuleStore(data_path("rules.sqlite3"))):
        pytest.skip("the rule store does not have the rollout operations yet")
    issues = pytest.importorskip("src.issues", reason="the issue list is not merged yet")
    # The issue API opens these files itself; the gate needs them registered as well.
    store = issues.IssueStore(data_path("issues.db"), data_path("issues_chain.jsonl"))
    monkeypatch.setattr("src.issues.store._default_store", store)

    def report(severity):
        r = c.post(
            "/api/issues",
            json={"user_id": "user-3", "rule_id": RULE_ID, "rule_version": 8, "stage": 25,
                  "severity": severity, "description": "Collateral demanded"},
        )  # fmt: skip
        assert r.status_code == 201, r.text
        return r.json()["issue_id"]

    login(c, "admin")
    report("low")  # an issue list that has never been used counts as not set up
    try:
        run_demonstration(c, monkeypatch, lambda: report("critical"))
    finally:
        store.close()


def run_demonstration(c, monkeypatch, raise_critical):
    monkeypatch.setattr(service, "MIN_STAGE_WINDOW", timedelta(0))

    login(c, "analyst")
    draft(c)
    scored = c.post(f"/api/backtest/{RULE_ID}/8").json()
    assert scored["self_test"]["passed"] and scored["impact"]["gate"] == "passed"
    assert scored["backtest"]["changed"] > 0 and scored["backtest"]["direction"]["stricter"] == 0
    assert {v["validator"]: v["passed"] for v in scored["validators"]}["V2_provenance"] is True

    login(c, "admin")
    assert c.post(f"/api/shadow/{RULE_ID}/8/start").status_code == 200
    assert "Gate 2" in stage(c, 5).json()["blocked_by"]
    for leg in ("compliance", "risk", "it"):
        login(c, leg)
        r = c.post(f"/api/gate2/{RULE_ID}/8/sign", json={"leg": leg, "decision": "approve"})
        assert r.status_code == 200, r.text
    assert r.json()["status"] == "passed"

    login(c, "admin")
    assert "Not enough seen yet" in stage(c, 5).json()["blocked_by"]
    for i in range(195):
        decide(c, (4 + i % 20) * LAKH, customer_id=f"CUST-{i:06d}")
    for n in range(1, 6):
        assert decide(c, 10 * LAKH, user_id=f"user-{n}")["rule_version"] == 7
    seen = c.get(f"/api/shadow/{RULE_ID}/8").json()
    assert seen["coverage_met"] and seen["unexplained"] == 0
    assert seen["differed"] == len(seen["differences"]) > 0

    r = stage(c, 5)
    assert r.status_code == 200, r.text
    assert (r.json()["stage"], r.json()["previous_version"]) == (5, 7)
    assert [current(c, f"user-{n}")["rule_version"] for n in range(1, 6)] == [8, 7, 7, 7, 7]
    mine = current(c, "user-1")
    assert mine["source_quote"] == QUOTE and mine["in_rollout"] and mine["effect"] == "no_match"

    for i in range(40):
        decide(c, (4 + i % 20) * LAKH, user_id=f"user-{i % 5 + 1}")
    r = stage(c, 25)
    assert r.status_code == 200, r.text
    assert c.get(f"/api/rollout/{RULE_ID}/cohort").json()["users"] == ["user-1", "user-2"]
    assert current(c, "user-2")["rule_version"] == 8

    issue_id = raise_critical()
    r = stage(c, 50)
    assert (r.status_code, r.json()["blocked_by"]) == (409, f"open critical issue {issue_id}")
    assert c.get(f"/api/rollout/{RULE_ID}").json()["armed"]

    r = c.post(f"/api/rollout/{RULE_ID}/rollback", json={"reason": "wrong", "issue_id": issue_id})
    assert r.status_code == 200, r.text
    assert {current(c, f"user-{n}")["rule_version"] for n in range(1, 6)} == {7}

    assert RuleStore(data_path("rules.sqlite3")).verify_audit_chain() == (True, None)
    ledger = Ledger(data_path("lifecycle.db"))
    assert ledger.verify_chain()
    signers = {e["payload"]["name"] for e in ledger.list_events() if e["action"] == "gate2.signed"}
    assert signers == {"Compliance Person", "Risk Person", "It Person"}
    ledger.close()


ROUTES = [
    ("post", f"/api/backtest/{RULE_ID}/8", None),
    ("get", f"/api/backtest/{RULE_ID}/8", None),
    ("get", f"/api/gate2/{RULE_ID}/8", None),
    ("post", f"/api/gate2/{RULE_ID}/8/sign", {"leg": "it", "decision": "approve"}),
    ("post", f"/api/shadow/{RULE_ID}/8/start", None),
    ("get", f"/api/shadow/{RULE_ID}/8", None),
    ("get", f"/api/rollout/{RULE_ID}", None),
    ("get", f"/api/rollout/{RULE_ID}/cohort", None),
    ("patch", f"/api/rollout/{RULE_ID}/stage", {"stage": 5, "reason": "x"}),
    ("post", f"/api/rollout/{RULE_ID}/rollback", {"reason": "x"}),
    ("post", "/api/mockbank/decide", {"facility_amount": 1, "user_id": "user-1",
     "borrower_class": "MSE", "purpose": "business", "sector": "trade"}),
    ("get", "/api/mockbank/user/user-1/current", None),
    ("post", f"/api/gate2/{RULE_ID}/8/revise", {"changes": {}}),
]  # fmt: skip


def test_every_route_needs_a_session(client):
    got = {(m, url): client.request(m, url, json=body).status_code for m, url, body in ROUTES}
    assert len(got) == len(ROUTES) and set(got.values()) == {401}, got


@pytest.mark.stub_dependency
def test_missing_things_are_404(bank_client):
    c = bank_client
    login(c, "admin")
    for method, url, body in ROUTES[:6]:
        assert c.request(method, url, json=body).status_code == 404, url
    assert c.get("/api/rollout/NOPE").status_code == 404
    assert c.post("/api/rollout/NOPE/rollback", json={"reason": "x"}).status_code == 404
    assert c.get("/api/mockbank/user/user-9/current").status_code == 404
    r = c.get("/api/mockbank/user/user-1/current").json()
    assert r["current"] is None and "not made an application" in r["note"]


@pytest.mark.stub_dependency
def test_roles_and_names_are_enforced(bank_client):
    c = bank_client
    login(c, "analyst")
    draft(c)
    sign = f"/api/gate2/{RULE_ID}/8/sign"
    assert c.post(sign, json={"leg": "risk", "decision": "approve"}).status_code == 403
    assert stage(c, 5).status_code == 403
    assert c.post(f"/api/rollout/{RULE_ID}/rollback", json={"reason": "x"}).status_code == 403
    login(c, "risk")
    ok = {"leg": "risk", "decision": "approve"}
    assert c.post(sign, json=ok | {"actor": "someone-else"}).status_code == 403
    assert c.post(sign, json=ok | {"actor": "risk@bank.test"}).status_code == 200
    assert c.post(sign, json={"leg": "it", "decision": "approve"}).status_code == 409
    # signing roles gain nothing an analyst has
    assert c.post(f"/api/backtest/{RULE_ID}/8").status_code == 403
    login(c, "viewer")
    assert c.get(f"/api/rollout/{RULE_ID}").status_code == 200
    assert c.request(*ROUTES[10][:2], json=ROUTES[10][2]).status_code == 403


@pytest.mark.stub_dependency
def test_bad_requests_are_422(bank_client):
    c = bank_client
    login(c, "admin")
    assert stage(c, 30).status_code == 422
    assert c.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": 5}).status_code == 422
    bad = dict(ROUTES[10][2], facility_amount=-1)
    assert c.post("/api/mockbank/decide", json=bad).status_code == 422
    nobody = {k: v for k, v in ROUTES[10][2].items() if k != "user_id"}
    assert c.post("/api/mockbank/decide", json=nobody).status_code == 422
    login(c, "analyst")
    draft(c)
    login(c, "it")
    r = c.post(f"/api/gate2/{RULE_ID}/8/sign", json={"leg": "it", "decision": "reject"})
    assert r.status_code == 422 and "reason" in r.json()["message"]


@pytest.mark.stub_dependency
def test_a_quote_that_is_not_in_the_circular_blocks_shadow(bank_client):
    c = bank_client
    login(c, "analyst")
    draft(c, source_quote="Banks may do as they please.")
    draft(c, version=9, source_circular="NEVER-READ")
    for version, words in ((8, "not found verbatim"), (9, "could not run")):
        login(c, "analyst")
        assert c.post(f"/api/backtest/{RULE_ID}/{version}").status_code == 200
        login(c, "admin")
        r = c.post(f"/api/shadow/{RULE_ID}/{version}/start")
        assert r.status_code == 409 and words in r.json()["blocked_by"]


def test_rollout_says_it_is_unavailable_while_the_store_lacks_it(bank_client):
    c = bank_client
    c.app.dependency_overrides.clear()
    if supports_rollout(RuleStore(data_path("rules.sqlite3"))):
        pytest.skip("the rule store now has the rollout operations")
    login(c, "admin")
    state = c.get(f"/api/rollout/{RULE_ID}").json()
    assert state["available"] is False
    assert "does not support versioned rollout yet" in state["unavailable_reason"]
    r = c.post(f"/api/rollout/{RULE_ID}/rollback", json={"reason": "x"})
    assert (r.status_code, r.json()["code"]) == (503, "unavailable")


def test_revise_rejected_creates_new_draft_and_enforces_role(bank_client):
    c = bank_client
    c.app.dependency_overrides.clear()

    login(c, "analyst")
    draft(c, version=8)

    # Reject via IT leg with destination="authoring"
    login(c, "it")
    r = c.post(
        f"/api/gate2/{RULE_ID}/8/sign",
        json={
            "leg": "it",
            "decision": "reject",
            "reason": "Threshold wording needs update",
            "destination": "authoring",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "rejected"

    # Non-analyst cannot revise
    assert c.post(f"/api/gate2/{RULE_ID}/8/revise", json={"changes": {}}).status_code == 403

    # Analyst cannot override immutable fields
    login(c, "analyst")
    r_bad = c.post(f"/api/gate2/{RULE_ID}/8/revise", json={"changes": {"status": "live"}})
    assert r_bad.status_code == 422, r_bad.text

    # Analyst revises rejected version 8 into new draft version 9
    new_dsl = (
        "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
        "THEN require_collateral = FALSE"
    )
    r_rev = c.post(f"/api/gate2/{RULE_ID}/8/revise", json={"changes": {"dsl": new_dsl}})
    assert r_rev.status_code == 201, r_rev.text
    body = r_rev.json()
    assert body["version"] == 9
    assert body["status"] == "draft"
    assert body["parent_version"] == 8
    assert body["dsl"] == new_dsl

    # Original rejected version 8 is untouched
    store = RuleStore(data_path("rules.sqlite3"))
    v8 = store.get_version(RULE_ID, 8)
    assert v8 is not None and v8.dsl != new_dsl
    assert store.verify_audit_chain() == (True, None)

    # Cannot revise a non-rejected draft version
    r_not_rej = c.post(f"/api/gate2/{RULE_ID}/9/revise", json={"changes": {}})
    assert r_not_rej.status_code == 409, r_not_rej.text

