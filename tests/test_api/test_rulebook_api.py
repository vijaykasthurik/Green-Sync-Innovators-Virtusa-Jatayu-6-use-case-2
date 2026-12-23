"""API tests for Milestone C4 — Rulebook endpoints (200, 401, 403, 404, 409, 422)."""

from __future__ import annotations

from pathlib import Path

from src.api import rulebook as rulebook_api
from src.audit.c6 import AuditLog
from src.rulebook import LocalRulebookSource, RulebookStore, fetch_updates
from src.rulebook.store import StandaloneDraftStandIn
from tests.test_api.conftest import login


def test_rulebook_api_status_codes(client, tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.db")
    store = RulebookStore(tmp_path / "rulebook.db", audit_log=audit)
    source = LocalRulebookSource()
    assert fetch_updates(source, store) == []
    standin = StandaloneDraftStandIn()

    rulebook_api.reset_rulebook_services(
        source=source,
        store=store,
        draft_creator=standin,
        audit=audit,
    )
    try:
        # 401 when unauthenticated
        assert client.get("/api/rulebook/entries").status_code == 401

        # 403 for non-admin fetch
        analyst_csrf = login(client, "analyst")
        assert (
            client.post("/api/rulebook/fetch", headers={"X-CSRF-Token": analyst_csrf}).status_code
            == 403
        )

        # Admin fetch after revision bump -> 1 pending update
        admin_csrf = login(client, "admin")
        source.publish_revision(
            rule_id="RULE-MSE-COLLATERAL-01",
            threshold_value=2500000.0,
            source_ref="RBI/2026-27/118",
            source_quote="Collateral-free loans up to Rs. 25 lakh.",
        )
        r_fetch = client.post("/api/rulebook/fetch", headers={"X-CSRF-Token": admin_csrf})
        assert r_fetch.status_code == 200
        assert r_fetch.json()["count"] == 1
        uid = r_fetch.json()["detected"][0]["update_id"]

        # 200 list pending updates
        r_list = client.get("/api/rulebook/updates?decision=pending")
        assert r_list.status_code == 200
        assert len(r_list.json()["items"]) == 1

        # 404 unknown update
        r_404 = client.patch(
            "/api/rulebook/updates/RBU-NOPE/decision",
            json={"decision": "approved", "reason": "ok"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_404.status_code == 404

        # 422 empty reason
        r_422 = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "approved", "reason": ""},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_422.status_code == 422

        # 200 approve -> draft status (never live)
        r_ok = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "approved", "reason": "Approved for consideration"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["draft"]["status"] == "draft"
        assert r_ok.json()["draft_backend"] == "stand_in_pending_rule_core_merge"

        # 409 already decided
        r_409 = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "rejected", "reason": "Duplicate"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_409.status_code == 409

        # Audit chain verifies end-to-end
        assert audit.verify_chain() is True
    finally:
        rulebook_api.reset_rulebook_services()
