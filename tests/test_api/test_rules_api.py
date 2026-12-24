"""API status-code matrix tests for Milestone 2 (/api/rules) — server-verified gates."""

from __future__ import annotations

from tests.test_api.conftest import login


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


def test_shadow_to_live_succeeds_when_gate2_and_shadow_pass(client):
    """Proves the real PATCH /api/rules/{id}/versions/{n}/status shadow -> live path works."""
    from src.api.storage import data_path
    from src.api.users import add_user
    from src.mockbank import seed
    from src.store.rules import RuleStore
    from tests.lifecycle_helpers import LAKH, RULE_ID
    from tests.test_api.conftest import PASSWORD

    circular = "RBI-MSME-AMENDMENT-2026-8bc69adf"
    quote = (
        "Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh"
    )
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
            "source_circular": circular,
            "source_quote": quote,
        },
    )
    assert r_draft.status_code == 201, r_draft.text
    r_bt = client.post(f"/api/backtest/{RULE_ID}/8")
    assert r_bt.status_code == 200, r_bt.text

    login(client, "admin")
    assert client.post(f"/api/shadow/{RULE_ID}/8/start").status_code == 200

    # Before Gate 2 is passed, PATCH shadow -> live must still fail closed (409).
    r_blocked = client.patch(
        f"/api/rules/{RULE_ID}/versions/8/status",
        json={"status": "live", "share": 100},
    )
    assert r_blocked.status_code == 409

    # Sign all three Gate 2 legs genuinely.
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
                "customer_id": f"CUST-R-{i:05d}",
                "facility_amount": (4 + i % 20) * LAKH,
                "borrower_class": "MSE",
                "purpose": "business",
                "sector": "trade",
            },
        )
        assert r_dec.status_code == 200, r_dec.text

    # Now PATCH /api/rules/{id}/versions/8/status shadow -> live MUST succeed (200).
    r_live = client.patch(
        f"/api/rules/{RULE_ID}/versions/8/status",
        json={"status": "live", "share": 100, "reason": "Gate 2 passed and shadow verified"},
    )
    assert r_live.status_code == 200, r_live.text
    assert r_live.json()["status"] == "live"
    assert r_live.json()["share"] == 100

    import json

    assert store.verify_audit_chain() == (True, None)
    audit = store.list_audit(RULE_ID)
    live_entry = next(
        e
        for e in audit
        if e.get("action") == "rollout.advance" and e.get("version") == 8
    )
    detail = (
        json.loads(live_entry["detail"])
        if isinstance(live_entry["detail"], str)
        else live_entry["detail"]
    )
    assert detail["supersedes"] == 7
    assert detail["gates_source"] == "server"
    assert detail["gates_checked"]["gate2"] is True
