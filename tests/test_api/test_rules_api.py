"""API status-code matrix tests for Milestone 2 (/api/rules) — server-verified gates."""

from __future__ import annotations

from tests.lifecycle_helpers import LAKH, RULE_ID
from tests.test_api.conftest import PASSWORD, login

CIRCULAR = "RBI-MSME-AMENDMENT-2026-8bc69adf"  # read by the recorded run the fixtures seed
QUOTE = "Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh"


def test_rules_endpoints_status_matrix(client):
    assert client.get("/api/rules/RULE-API-1").status_code == 401

    login(client, "analyst")
    assert client.get("/api/rules/RULE-MISSING").status_code == 404

    r422 = client.post(
        "/api/rules/RULE-API-1/versions",
        json={
            "version": 1,
            "status": "live",
            "dsl": "IF facility_amount > 500000 THEN require_collateral = TRUE",
        },
    )
    assert r422.status_code == 422

    r201 = client.post(
        "/api/rules/RULE-API-1/versions",
        json={
            "version": 1,
            "dsl": "IF borrower_class == 'MSE' AND facility_amount > 500000 "
            "THEN require_collateral = TRUE",
        },
    )
    assert r201.status_code == 201
    assert r201.json()["status"] == "draft" and r201.json()["share"] is None

    r403 = client.patch("/api/rules/RULE-API-1/versions/1/status", json={"status": "shadow"})
    assert r403.status_code == 403

    login(client, "admin")

    # Client-supplied gates_passed is REFUSED with 422 (extra="forbid") — never trusted.
    all_shadow = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    r422_gates = client.patch(
        "/api/rules/RULE-API-1/versions/1/status",
        json={"status": "shadow", "gates_passed": all_shadow},
    )
    assert r422_gates.status_code == 422

    # Without real server-side backtest/scoring evidence, draft -> shadow MUST return 409.
    r409_gate = client.patch(
        "/api/rules/RULE-API-1/versions/1/status",
        json={"status": "shadow"},
    )
    assert r409_gate.status_code == 409
    assert "validators" in r409_gate.json()["message"]

    # Illegal transition draft -> live MUST return 409.
    r409_ill = client.patch("/api/rules/RULE-API-1/versions/1/status", json={"status": "live"})
    assert r409_ill.status_code == 409

    # Version remains safely in draft.
    assert client.get("/api/rules/RULE-API-1").status_code == 404
    versions = client.get("/api/rules/RULE-API-1/versions").json()
    assert len(versions) == 1 and versions[0]["status"] == "draft"


def _candidate_ready_to_promote(client):
    """v7 live, v8 in shadow with Gate 2 signed and shadow coverage met. Leaves admin signed in."""
    from src.api.storage import data_path
    from src.api.users import add_user
    from src.mockbank import seed
    from src.store.rules import RuleStore

    for role in ("compliance", "risk", "it"):
        add_user(f"{role}@bank.test", f"{role.title()} Signer", role, PASSWORD)

    store = RuleStore(data_path("rules.sqlite3"))
    seed.import_baseline(store, actor="test")

    login(client, "analyst")
    r_draft = client.post(
        f"/api/rules/{RULE_ID}/versions",
        json={
            "version": 8,
            "dsl": "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
            "THEN require_collateral = TRUE",
            "action": "require",
            "subject": "Collateral requirement for MSE credit facilities",
            "parent_version": 7,
            "source_circular": CIRCULAR,
            "source_quote": QUOTE,
        },
    )
    assert r_draft.status_code == 201, r_draft.text
    r_bt = client.post(f"/api/backtest/{RULE_ID}/8")
    assert r_bt.status_code == 200, r_bt.text

    login(client, "admin")
    assert client.post(f"/api/shadow/{RULE_ID}/8/start").status_code == 200

    for leg in ("compliance", "risk", "it"):
        login(client, leg)
        r_sign = client.post(
            f"/api/gate2/{RULE_ID}/8/sign",
            json={"leg": leg, "decision": "approve"},
        )
        assert r_sign.status_code == 200, r_sign.text
    assert r_sign.json()["status"] == "passed"

    # Run enough shadow observations to meet coverage with zero unexplained disagreements.
    login(client, "admin")
    for i in range(200):
        r_dec = client.post(
            "/api/mockbank/decide",
            json={
                "rule_id": RULE_ID,
                "customer_id": f"CUST-R-{i:05d}",
                "facility_amount": (4 + i % 20) * LAKH,
                "borrower_class": "MSE",
                "purpose": "business",
                "sector": "trade",
            },
        )
        assert r_dec.status_code == 200, r_dec.text
    return store


def _report(client, severity: str) -> str:
    r = client.post(
        "/api/issues",
        json={
            "user_id": "user-3",
            "rule_id": RULE_ID,
            "rule_version": 8,
            "stage": 5,
            "severity": severity,
            "description": "Collateral demanded",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["issue_id"]


def _status(client, version: int, **body):
    return client.patch(f"/api/rules/{RULE_ID}/versions/{version}/status", json=body)


def _stage(client, stage: int):
    return client.patch(f"/api/rollout/{RULE_ID}/stage", json={"stage": stage, "reason": "test"})


def _live(store):
    live = store.get_live(RULE_ID)
    return None if live is None else (live.version, live.share)


def test_status_route_never_promotes_and_the_rollout_route_does(client):
    store = _candidate_ready_to_promote(client)
    _report(client, "low")  # an issue list that was never used counts as not set up

    # Every gate passes, and the status route still refuses, with or without a share.
    for body in ({"status": "live"}, {"status": "live", "share": 100}):
        r = _status(client, 8, **body)
        assert r.status_code == 409, r.text
        assert r.json()["code"] == "use_rollout"
        assert f"/api/rollout/{RULE_ID}/stage" in r.json()["message"]
    assert _live(store) == (7, 100)

    r = _stage(client, 5)
    assert r.status_code == 200, r.text
    assert _live(store) == (8, 5)
    assert store.verify_audit_chain() == (True, None)


def test_open_critical_issue_blocks_every_route_to_live(client):
    store = _candidate_ready_to_promote(client)
    issue_id = _report(client, "critical")

    assert _status(client, 8, status="live").status_code == 409
    assert _status(client, 8, status="live", share=100, allow_supersede=True).status_code != 200
    r = _stage(client, 5)
    assert r.status_code == 409, r.text
    assert r.json()["blocked_by"] == f"open critical issue {issue_id}"
    assert _live(store) == (7, 100)


def test_retiring_the_live_version_needs_an_explicit_withdrawal(client):
    store = _candidate_ready_to_promote(client)

    # The old flag alone used to leave the rule with no live version at all.
    assert _status(client, 7, status="retired", allow_supersede=True).status_code == 422
    assert _status(client, 7, status="retired").status_code == 409
    assert _live(store) == (7, 100)

    r = _status(client, 7, status="retired", withdraw_rule=True)
    assert r.status_code == 200, r.text
    assert _live(store) is None
    # No share was named, so the retired version keeps the one it had.
    assert r.json()["share"] == 100


def test_a_request_without_a_share_keeps_the_current_one(client):
    _candidate_ready_to_promote(client)
    _report(client, "low")
    assert _stage(client, 5).status_code == 200

    r = _status(client, 8, status="retired", withdraw_rule=True)
    assert r.status_code == 200, r.text
    assert r.json()["share"] == 5  # not wiped to null, which would read as everyone
