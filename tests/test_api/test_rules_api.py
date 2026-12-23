"""API status-code matrix tests for Milestone 2 (/api/rules)."""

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
    r409_gate = client.patch(
        "/api/rules/RULE-API-1/versions/1/status", json={"status": "shadow", "gates_passed": {}}
    )
    assert r409_gate.status_code == 409
    assert "validators" in r409_gate.json()["message"]

    r409_ill = client.patch("/api/rules/RULE-API-1/versions/1/status", json={"status": "live"})
    assert r409_ill.status_code == 409

    all_shadow = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    all_live = {g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")}
    assert (
        client.patch(
            "/api/rules/RULE-API-1/versions/1/status",
            json={"status": "shadow", "gates_passed": all_shadow},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/rules/RULE-API-1/versions/1/status",
            json={"status": "live", "share": 100, "gates_passed": all_live},
        ).status_code
        == 200
    )
    assert client.get("/api/rules/RULE-API-1").status_code == 200
    assert len(client.get("/api/rules/RULE-API-1/versions").json()) == 1
