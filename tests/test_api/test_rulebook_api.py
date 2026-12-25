"""API tests for Milestone C4 — Rulebook endpoints integrated with real RuleStore."""

from __future__ import annotations

from pathlib import Path

from src.api import rulebook as rulebook_api
from src.audit.c6 import AuditLog
from src.rulebook import LocalRulebookSource, RulebookStore, fetch_updates
from src.store.rules import RuleStore
from tests.rulebook_helpers import ENTRIES
from tests.test_api.conftest import login


def test_rulebook_api_creates_real_draft_in_rule_store_and_status_codes(client, tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.db")
    store = RulebookStore(tmp_path / "rulebook.db", audit_log=audit)
    source = LocalRulebookSource(ENTRIES)
    assert fetch_updates(source, store) == []

    # Use the REAL RuleStore adapter writing to the API's own rules.sqlite3.
    rulebook_api.reset_rulebook_services(
        source=source,
        store=store,
        draft_creator=rulebook_api.RuleStoreDraftCreator(),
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
        quote = "Collateral-free loans up to Rs. 25 lakh."
        source.publish_revision(
            rule_id="RULE-MSE-COLLATERAL-01",
            threshold_value=2500000.0,
            source_ref="RBI/2026-27/118",
            source_quote=quote,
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

        # 422 a name chosen by the caller, and nothing is decided
        r_spoof = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "approved", "reason": "ok", "actor": "someone-else"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_spoof.status_code == 422
        pending = client.get("/api/rulebook/updates?decision=pending").json()["items"]
        assert [u["update_id"] for u in pending] == [uid]

        # 200 approve -> REAL draft row in Akash's RuleStore (NEVER live)
        r_ok = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "approved", "reason": "Approved for consideration"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_ok.status_code == 200
        admin_id = client.get("/api/auth/me").json()["user"]["id"]
        assert r_ok.json()["update"]["decided_by"] == admin_id
        assert audit.list_events()[-1]["actor"] == admin_id
        assert r_ok.json()["draft"]["status"] == "draft"
        assert r_ok.json()["draft_backend"] == "rule_store"

        # Confirm persisted draft via Akash's real GET /api/rules/{id}/versions endpoint
        r_versions = client.get("/api/rules/RULE-MSE-COLLATERAL-01/versions")
        assert r_versions.status_code == 200
        versions = r_versions.json()
        assert len(versions) == 1
        assert versions[0]["status"] == "draft"
        assert versions[0]["share"] is None
        assert versions[0]["source_circular"] == "RBI/2026-27/118"
        assert versions[0]["source_quote"] == quote

        # No live rule exists
        assert client.get("/api/rules/RULE-MSE-COLLATERAL-01").status_code == 404

        # 409 already decided
        r_409 = client.patch(
            f"/api/rulebook/updates/{uid}/decision",
            json={"decision": "rejected", "reason": "Duplicate"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r_409.status_code == 409

        # Both audit chains verify end-to-end
        assert audit.verify_chain() is True
        from src.api.storage import data_path

        ok, bad_idx = RuleStore(data_path("rules.sqlite3")).verify_audit_chain()
        assert ok is True and bad_idx is None
    finally:
        rulebook_api.reset_rulebook_services()
