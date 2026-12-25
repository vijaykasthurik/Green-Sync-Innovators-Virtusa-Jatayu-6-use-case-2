"""Unit & transaction tests for Milestone C4 — Rulebook source, store, and audit chain."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.audit.c6 import AuditLog
from src.rulebook import (
    AlreadyDecidedError,
    DraftCreationError,
    LocalRulebookSource,
    RulebookEntry,
    RulebookStore,
    fetch_updates,
)
from src.rulebook.store import MissingSourceQuoteError, StandaloneDraftStandIn
from tests.rulebook_helpers import ENTRIES


class FailingDraftCreator:
    """Stand-in that simulates POST /api/rules/{id}/versions failing."""

    def create_draft(self, *, entry: RulebookEntry, actor: str, reason: str):
        raise DraftCreationError("rule store rejected draft")


def _make_store(tmp_path: Path):
    audit = AuditLog(tmp_path / "audit.db")
    store = RulebookStore(tmp_path / "rulebook.db", audit_log=audit)
    source = LocalRulebookSource(ENTRIES)
    assert fetch_updates(source, store) == []
    return source, store, audit


def test_revision_change_produces_exactly_one_pending_update(tmp_path: Path):
    source, store, audit = _make_store(tmp_path)
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote="Banks shall extend collateral-free loans up to Rs. 25 lakh.",
    )
    first = fetch_updates(source, store)
    second = fetch_updates(source, store)
    assert len(first) == 1
    assert first[0].decision == "pending"
    assert first[0].from_revision == 7
    assert first[0].to_revision == 8
    assert second == []
    assert len(store.list_updates(decision="pending")) == 1
    assert audit.verify_chain() is True


def test_approval_creates_draft_carrying_quote_and_audits(tmp_path: Path):
    source, store, audit = _make_store(tmp_path)
    quote = "Banks shall extend collateral-free loans up to Rs. 25 lakh."
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote=quote,
    )
    upd = fetch_updates(source, store)[0]
    standin = StandaloneDraftStandIn()

    decided, draft = store.decide_update(
        update_id=upd.update_id,
        decision="approved",
        reason="Match revised circular",
        actor="admin@bank.test",
        draft_creator=standin,
    )
    assert decided.decision == "approved"
    assert draft is not None
    assert draft.status == "draft"
    assert draft.source_ref == "RBI/2026-27/118"
    assert draft.source_quote == quote
    assert len(standin.created) == 1

    events = audit.list_events()
    assert any(e["action"] == "rulebook.update.approved" for e in events)
    assert audit.verify_chain() is True

    with pytest.raises(AlreadyDecidedError):
        store.decide_update(
            update_id=upd.update_id,
            decision="rejected",
            reason="Too late",
            actor="admin@bank.test",
        )


def test_failed_draft_creation_rolls_back_decision_to_pending(tmp_path: Path):
    source, store, audit = _make_store(tmp_path)
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote="Collateral-free loans up to Rs. 25 lakh.",
    )
    upd = fetch_updates(source, store)[0]

    with pytest.raises(DraftCreationError):
        store.decide_update(
            update_id=upd.update_id,
            decision="approved",
            reason="Try approve",
            actor="admin@bank.test",
            draft_creator=FailingDraftCreator(),
        )

    still_pending = store.get_update(upd.update_id)
    assert still_pending is not None
    assert still_pending.decision == "pending"
    assert still_pending.decided_by is None
    assert not any(e["action"] == "rulebook.update.approved" for e in audit.list_events())
    assert audit.verify_chain() is True


def test_rejection_creates_no_version_records_reason_and_audits(tmp_path: Path):
    source, store, audit = _make_store(tmp_path)
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote="Collateral-free loans up to Rs. 25 lakh.",
    )
    upd = fetch_updates(source, store)[0]
    standin = StandaloneDraftStandIn()

    decided, draft = store.decide_update(
        update_id=upd.update_id,
        decision="rejected",
        reason="Superseded by circular 119",
        actor="admin@bank.test",
        draft_creator=standin,
    )
    assert decided.decision == "rejected"
    assert decided.decision_reason == "Superseded by circular 119"
    assert draft is None
    assert standin.created == []
    assert any(e["action"] == "rulebook.update.rejected" for e in audit.list_events())
    assert audit.verify_chain() is True


def test_missing_source_quote_refuses_approval(tmp_path: Path):
    source, store, _ = _make_store(tmp_path)
    source.publish_revision(
        rule_id="RULE-MSE-COLLATERAL-01",
        threshold_value=2500000.0,
        source_ref="RBI/2026-27/118",
        source_quote="   ",
    )
    upd = fetch_updates(source, store)[0]
    standin = StandaloneDraftStandIn()

    with pytest.raises(MissingSourceQuoteError):
        store.decide_update(
            update_id=upd.update_id,
            decision="approved",
            reason="Missing quote test",
            actor="admin@bank.test",
            draft_creator=standin,
        )
    reloaded = store.get_update(upd.update_id)
    assert reloaded is not None and reloaded.decision == "pending"
