"""Tests for Milestone C5 — Admin dashboard aggregator and SSE stream."""

from __future__ import annotations

from pathlib import Path

from src.api import rulebook as rulebook_api
from src.audit.c6 import AuditLog
from src.rulebook import LocalRulebookSource, RulebookStore, fetch_updates
from src.rulebook.store import StandaloneDraftStandIn
from tests.rulebook_helpers import ENTRIES
from tests.test_api.conftest import login


def test_admin_dashboard_aggregates_and_reports_missing_sections_honestly(client, tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.db")
    store = RulebookStore(tmp_path / "rulebook.db", audit_log=audit)
    source = LocalRulebookSource(ENTRIES)
    fetch_updates(source, store)
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote="Collateral-free loans up to Rs. 25 lakh.",
    )
    fetch_updates(source, store)

    rulebook_api.reset_rulebook_services(
        source=source,
        store=store,
        draft_creator=StandaloneDraftStandIn(),
        audit=audit,
    )
    try:
        # 401 when unauthenticated
        assert client.get("/api/admin/dashboard").status_code == 401

        login(client, "admin")
        r = client.get("/api/admin/dashboard")
        assert r.status_code == 200
        body = r.json()

        # Real pending update from src/rulebook/
        assert body["pending_updates"]["reason"] is None
        assert len(body["pending_updates"]["value"]) == 1

        # Real open_issues summary from src/issues/store.py::list_open_issues_summary
        assert body["open_issues"]["reason"] is None
        assert body["open_issues"]["value"] == []

        # Unavailable backends MUST return null WITH a reason, never empty lists/objects
        for key in ("rollout", "gate2", "monitors"):
            assert body[key]["value"] is None
            assert isinstance(body[key]["reason"], str) and body[key]["reason"].strip()
    finally:
        rulebook_api.reset_rulebook_services()


def test_admin_events_requires_auth(client):
    assert client.get("/api/admin/events").status_code == 401
