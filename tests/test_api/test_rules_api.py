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
