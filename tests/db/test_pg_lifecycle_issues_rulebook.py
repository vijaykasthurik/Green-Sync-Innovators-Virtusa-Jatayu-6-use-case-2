"""Live Postgres tests for lifecycle ledger, issues, and rulebook stores.

Runs strictly against ``TEST_POSTGRES_URL`` (never ``vincara``).
Skips cleanly when ``TEST_POSTGRES_URL`` is unset.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from tests.conftest import get_test_postgres_url

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _require_test_pg() -> str:
    url = get_test_postgres_url()
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    import psycopg

    with psycopg.connect(url, connect_timeout=15) as con:
        db = con.execute("SELECT current_database()").fetchone()[0]
    assert db != "vincara", f"Refusing to run destructive test against {db}"
    return url


def _truncate_item2_tables(url: str) -> None:
    import psycopg

    with psycopg.connect(url, connect_timeout=15) as con:
        db = con.execute("SELECT current_database()").fetchone()[0]
        assert db != "vincara", f"Refusing to truncate {db}"
        con.execute(
            "TRUNCATE TABLE "
            "scorings, gate2_signatures, shadow_evaluations, served_decisions, "
            "issues, issues_chain, rulebook_entries, rulebook_updates, "
            "rule_versions, rule_audit, audit_events "
            "RESTART IDENTITY CASCADE"
        )
        con.commit()


def test_pg_ledger_signatures_monitors_and_append_only() -> None:
    import psycopg

    from src.audit.c6 import AuditEvent
    from src.contracts.rule import RuleStatus, RuleVersion
    from src.gate2.signatures import SignatureRefused, gate2_state, sign
    from src.rollout.issues_adapter import IssueCheck, IssueStatus
    from src.rollout.monitors import read_monitors
    from src.rollout.pg_ledger import PgLedger
    from src.store.pg_rules import PgRuleStore

    url = _require_test_pg()
    _truncate_item2_tables(url)

    store = PgRuleStore(url)
    ledger = PgLedger(url)
    rid = f"R-PG-LEDGER-{uuid.uuid4().hex[:6]}"
    rv = RuleVersion(
        rule_id=rid,
        version=1,
        status=RuleStatus.DRAFT,
        description="Test rule for PgLedger",
        dsl="IF facility_amount > 10 THEN action = 'review'",
        action="review",
        subject="msme",
        source_quote="Test verbatim quote for Gate 2.",
        created_at="2026-12-28T00:00:00+00:00",
        created_by="u-author",
    )
    store.create_draft(rv, actor="u-author", role="analyst")

    # Scoring row + audit event atomically
    ledger.write(
        AuditEvent(
            trace_id=f"rule:{rid}",
            actor="u-author",
            action="backtest.scored",
            outcome="ok",
            payload={"rule_id": rid, "version": 1},
        ),
        table="scorings",
        row={
            "rule_id": rid,
            "version": 1,
            "body": json.dumps({"score": 0.9}),
            "actor": "u-author",
            "created_at": "2026-12-28T00:00:01+00:00",
        },
    )

    # Gate 2 signatures: approve compliance, reject duplicate leg & duplicate actor
    sign(
        store,
        ledger,
        rid,
        1,
        leg="compliance",
        decision="approve",
        reason="Compliant with clause",
        destination=None,
        actor="u-comp",
        actor_name="Comp Officer",
        actor_role="compliance",
    )
    with pytest.raises(SignatureRefused):
        sign(
            store,
            ledger,
            rid,
            1,
            leg="compliance",
            decision="approve",
            reason="Duplicate leg attempt",
            destination=None,
            actor="u-comp-2",
            actor_name="Comp Officer 2",
            actor_role="compliance",
        )
    with pytest.raises(SignatureRefused):
        sign(
            store,
            ledger,
            rid,
            1,
            leg="risk",
            decision="approve",
            reason="Duplicate actor attempt",
            destination=None,
            actor="u-comp",
            actor_name="Comp Officer",
            actor_role="risk",
        )
    state = gate2_state(ledger, rid, 1)
    assert len(state.signatures) == 1
    assert state.signatures[0].leg == "compliance"

    # Reject on risk leg with destination
    sign(
        store,
        ledger,
        rid,
        1,
        leg="risk",
        decision="reject",
        reason="Needs tighter cap",
        destination="authoring",
        actor="u-risk",
        actor_name="Risk Officer",
        actor_role="risk",
    )
    assert len(gate2_state(ledger, rid, 1).signatures) == 2

    # Shadow evaluation + served decisions -> exercise read_monitors (IS NOT NULL)
    ledger.record(
        "shadow_evaluations",
        {
            "rule_id": rid,
            "version": 1,
            "live_version": 0,
            "application_id": "app-1",
            "live_effect": "allow",
            "shadow_effect": "review",
            "reason": "test",
            "in_band": 1,
            "application": "{}",
            "evaluated_at": "2026-12-28T00:00:02+00:00",
        },
    )
    ledger.record(
        "served_decisions",
        {
            "rule_id": rid,
            "version": 1,
            "live_version": 1,
            "subject": "cust-1",
            "outcome": "review",
            "effect": "review",
            "other_version": 0,
            "other_effect": "allow",
            "application": "{}",
            "decided_at": "2026-12-28T00:00:03+00:00",
        },
    )
    monitors = read_monitors(
        ledger,
        rid,
        1,
        "2026-12-28T00:00:00+00:00",
        IssueCheck(status=IssueStatus.NO_CRITICAL, reason="none"),
    )
    assert {m.name for m in monitors} == {
        "decisions",
        "critical issues",
        "error rate",
        "disagreement",
    }
    assert next(m for m in monitors if m.name == "decisions").status == "green"

    # Append-only triggers on all 4 new ledger tables
    with psycopg.connect(url, connect_timeout=15) as con:
        for tbl in ("scorings", "gate2_signatures", "shadow_evaluations", "served_decisions"):
            with pytest.raises(psycopg.errors.RaiseException):
                with con.transaction():
                    con.execute(f"DELETE FROM {tbl}")
            with pytest.raises(psycopg.errors.RaiseException):
                with con.transaction():
                    con.execute(f"UPDATE {tbl} SET rule_id = 'tampered'")

    assert ledger.verify_chain() is True


def test_pg_issue_store_chain_and_actions() -> None:
    import psycopg

    from src.audit.pg_audit import PgAuditLog
    from src.issues.models import IssueCreate
    from src.issues.pg_store import PgIssueStore

    url = _require_test_pg()
    _truncate_item2_tables(url)

    audit = PgAuditLog(url, trace_id="issues")
    store = PgIssueStore(url, audit_log=audit, trace_id="issues")

    iss_crit = store.report(
        IssueCreate(
            user_id="u-1",
            rule_id="R-ISS-1",
            rule_version=2,
            stage=25,
            severity="critical",
            description="Wrong fee cap applied",
        )
    )
    iss_low = store.report(
        IssueCreate(
            user_id="u-2",
            rule_id="R-ISS-1",
            rule_version=2,
            stage=25,
            severity="low",
            description="Minor wording issue",
        )
    )
    assert iss_crit.armed is True
    assert iss_low.armed is False
    assert store.find_open_critical("R-ISS-1", 2) == (True, iss_crit.issue_id)

    ack = store.record_action(
        iss_crit.issue_id, action="acknowledge", reason="Investigating", actor="u-admin"
    )
    assert ack.status == "acknowledged"
    assert store.find_open_critical("R-ISS-1", 2) == (True, iss_crit.issue_id)

    held = store.record_action(
        iss_crit.issue_id, action="hold", reason="Paused rollout", actor="u-admin"
    )
    assert held.status == "held"

    res = store.record_action(
        iss_crit.issue_id, action="resolve", reason="Fixed and verified", actor="u-admin"
    )
    assert res.status == "resolved"
    assert res.armed is False
    assert store.find_open_critical("R-ISS-1", 2) == (False, None)

    assert len(store.iter_events()) == 5
    assert store.verify_chain() == (True, None)
    assert audit.verify_chain() is True
    assert len(store.list()) == 2
    assert len(store.list(status="open")) == 1

    # Missing issue raises KeyError cleanly
    with pytest.raises(KeyError):
        store.record_action("ISS-9999", action="acknowledge", reason="missing", actor="u-admin")

    # issues_chain append-only triggers
    with psycopg.connect(url, connect_timeout=15) as con:
        with pytest.raises(psycopg.errors.RaiseException):
            with con.transaction():
                con.execute("DELETE FROM issues_chain")
        with pytest.raises(psycopg.errors.RaiseException):
            with con.transaction():
                con.execute("UPDATE issues_chain SET prev_hash = 'tampered'")


def test_pg_rulebook_store_rollback_and_draft_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.api.rulebook import RuleStoreDraftCreator
    from src.audit.pg_audit import PgAuditLog
    from src.rulebook.models import RulebookEntry
    from src.rulebook.pg_store import PgRulebookStore
    from src.rulebook.store import AlreadyDecidedError, DraftCreationError
    from src.store.pg_rules import PgRuleStore

    url = _require_test_pg()
    _truncate_item2_tables(url)
    monkeypatch.setenv("DATABASE_URL", url)

    audit = PgAuditLog(url, trace_id="rulebook")
    store = PgRulebookStore(url, audit_log=audit, trace_id="rulebook")

    e1 = RulebookEntry(
        entry_id="RB-1-v1",
        rule_id="R-RB-1",
        revision=1,
        subject="msme",
        condition_field="collateral_value",
        condition_op="<=",
        threshold_value=10.0,
        threshold_unit="lakh",
        action="waive_collateral",
        effective_from="2026-01-01",
        source_ref="RBI/2026/01",
        source_quote="No collateral required up to 10 lakh.",
        fetched_at="2026-12-28T00:00:00+00:00",
    )
    e2 = e1.model_copy(
        update={
            "entry_id": "RB-1-v2",
            "revision": 2,
            "threshold_value": 25.0,
            "source_ref": "RBI/2026/99",
            "source_quote": "No collateral required up to 25 lakh.",
            "fetched_at": "2026-12-28T01:00:00+00:00",
        }
    )
    assert store.record_fetched_entry(e1) is None
    assert store.record_fetched_entry(e1) is None  # duplicate revision ignored
    upd = store.record_fetched_entry(e2)
    assert upd is not None and upd.decision == "pending"

    class _FailingCreator:
        def create_draft(self, *, entry: RulebookEntry, actor: str, reason: str) -> Any:
            raise DraftCreationError("boom")

    with pytest.raises(DraftCreationError):
        store.decide_update(
            update_id=upd.update_id,
            decision="approved",
            reason="Approve test",
            actor="u-admin",
            draft_creator=_FailingCreator(),
        )
    # Must have rolled back to pending
    still_pending = store.get_update(upd.update_id)
    assert still_pending is not None and still_pending.decision == "pending"

    # Real draft creator writing to PgRuleStore creates a DRAFT (never live)
    pg_rules = PgRuleStore(url)
    creator = RuleStoreDraftCreator(rule_store=pg_rules)
    decided, draft = store.decide_update(
        update_id=upd.update_id,
        decision="approved",
        reason="Verified against RBI/2026/99",
        actor="u-admin",
        draft_creator=creator,
    )
    assert decided.decision == "approved"
    assert draft is not None and draft.status == "draft"
    assert pg_rules.get_live("R-RB-1") is None
    versions = pg_rules.list_versions("R-RB-1")
    assert len(versions) == 1 and versions[0].status.value == "draft"

    with pytest.raises(AlreadyDecidedError):
        store.decide_update(
            update_id=upd.update_id,
            decision="rejected",
            reason="Too late",
            actor="u-admin",
        )
    assert audit.verify_chain() is True


def test_api_lifecycle_audit_reads_postgres_without_local_files(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from src.api.app import create_app
    from src.api.auth import SessionCtx, User, current_session
    from src.api.config import get_settings
    from src.audit.c6 import AuditEvent
    from src.audit.pg_audit import PgAuditLog
    from src.contracts.rule import RuleStatus, RuleVersion
    from src.issues.models import IssueCreate
    from src.issues.pg_store import PgIssueStore
    from src.rollout.pg_ledger import PgLedger
    from src.store.pg_rules import PgRuleStore

    url = _require_test_pg()
    _truncate_item2_tables(url)

    empty_dir = tmp_path / "empty_api_data"
    empty_dir.mkdir()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("API_DATA_DIR", str(empty_dir))
    get_settings.cache_clear()
    try:
        # Seed one record in each of rules, lifecycle, issues strictly in Postgres
        rules = PgRuleStore(url)
        rules.create_draft(
            RuleVersion(
                rule_id="R-AUD-1",
                version=1,
                status=RuleStatus.DRAFT,
                description="Audit smoke",
                dsl="IF x == 1 THEN ok",
                action="ok",
                subject="msme",
                source_quote="Quote",
                created_at="2026-12-28T00:00:00+00:00",
                created_by="u-admin",
            ),
            actor="u-admin",
            role="admin",
        )
        ledger = PgLedger(url)
        ledger.write(
            AuditEvent(
                trace_id="rule:R-AUD-1",
                actor="u-admin",
                action="backtest.started",
                outcome="ok",
                payload={"rule_id": "R-AUD-1"},
            )
        )
        issues = PgIssueStore(url, audit_log=PgAuditLog(url, trace_id="issues"), trace_id="issues")
        issues.report(
            IssueCreate(
                user_id="u-1",
                rule_id="R-AUD-1",
                rule_version=1,
                stage=5,
                severity="low",
                description="Smoke test issue",
            )
        )

        app = create_app()
        admin = User(id="u-admin", email="admin@test.local", name="Admin", role="admin")
        app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="c")
        with TestClient(app) as client:
            resp = client.get("/api/lifecycle/audit")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["verified"] is True, body
        by_rec = {r["record"]: r for r in body["records"]}
        assert by_rec["rules"]["verified"] is True and by_rec["rules"]["events"] >= 1
        assert by_rec["lifecycle"]["verified"] is True and by_rec["lifecycle"]["events"] == 1
        assert by_rec["issues"]["verified"] is True and by_rec["issues"]["events"] == 1

        # Zero local SQLite/JSONL files should have been created for these stores
        for fname in (
            "rules.sqlite3",
            "lifecycle.db",
            "issues.db",
            "issues_chain.jsonl",
            "issues_audit.db",
        ):
            assert not (empty_dir / fname).exists(), f"Unexpected local file created: {fname}"
    finally:
        get_settings.cache_clear()
