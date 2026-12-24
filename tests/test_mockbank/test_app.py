from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.contracts.rule import RuleStatus
from src.mockbank import app as bank
from src.mockbank import seed
from src.rollout.ledger import Ledger
from src.rules import evaluate as shared
from src.store.rules import IllegalTransition, NotAuthorised, RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, application, rule


@pytest.fixture()
def env(tmp_path):
    store, ledger = RuleStore(tmp_path / "rules.db"), Ledger(tmp_path / "life.db")
    yield store, ledger
    ledger.close()


def test_import_is_repeatable_and_the_audit_admits_no_gates_ran(env):
    assert len(seed.import_baseline(env[0], actor="me")) == 3
    assert seed.import_baseline(env[0], actor="me") == []
    live = env[0].get_live(RULE_ID)
    assert (live.version, live.status, live.share) == (7, RuleStatus.LIVE, 100)
    audit = env[0].list_audit(RULE_ID)
    assert [e["action"] for e in audit] == ["rule.draft.created", "rule.imported"]
    detail = json.loads(audit[-1]["detail"])
    assert detail["gates_checked"] == {} and detail["gates_source"] == "not_run"
    assert len(detail["gates_not_run"]) == 7 and "NOT run" in detail["reason"]
    assert env[0].verify_audit_chain() == (True, None)


def test_an_import_cannot_be_used_to_promote_a_version(env):
    store = env[0]
    go = {"actor": "me", "actor_role": "admin", "reason": "x"}
    seed.import_baseline(store, actor="me")
    store.create_draft(rule(8), actor="me")
    with pytest.raises(IllegalTransition, match="no other version"):
        store.import_live(RULE_ID, 8, **go)
    store.create_draft(rule(1, rule_id="RULE-NEW"), actor="me")
    with pytest.raises(NotAuthorised):
        store.import_live("RULE-NEW", 1, **(go | {"actor_role": "analyst"}))
    assert store.get_live(RULE_ID).version == 7 and store.get_live("RULE-NEW") is None
    # Nor is it reachable from outside: only the seeding command calls it.
    callers = [p for p in Path("src").rglob("*.py") if ".import_live(" in p.read_text("utf-8")]
    assert callers == [Path("src/mockbank/seed.py")]


def test_a_failed_record_is_returned_with_the_decision(env, monkeypatch):
    seed.import_baseline(env[0], actor="me")
    good = bank.decide(*env, RULE_ID, "user-1", application(1, 6 * LAKH))
    assert (good.decision_record, good.shadow_record) == ("saved", "not_running")
    assert bank.current_for(*env, RULE_ID, "user-1").decision_record == "not_attempted"

    def full(*_):
        raise OSError("disk full")

    monkeypatch.setattr(env[1], "record", full)
    lost = bank.decide(*env, RULE_ID, "user-1", application(2, 6 * LAKH))
    assert (lost.effect, lost.decision_record) == (good.effect, "failed")


def test_a_decision_carries_rule_version_and_quote_or_says_there_is_none(env):
    seed.import_baseline(env[0], actor="me")
    d = bank.decide(*env, RULE_ID, "user-1", application(1, 6 * LAKH))
    assert (d.rule_id, d.rule_version, d.effect) == (RULE_ID, 7, "require_collateral = TRUE")
    assert d.source_quote is None and d.source_note == bank.NO_QUOTE


def test_the_bank_and_the_shadow_use_the_shared_evaluate():
    from src.backtest import harness
    from src.shadow import service

    assert bank.evaluate is harness.evaluate is service.evaluate is shared.evaluate


def test_no_live_version_and_no_application_are_different_answers(env):
    with pytest.raises(bank.NoServingVersion):
        bank.decide(*env, RULE_ID, "user-1", application(1, 1))
    assert bank.current_for(*env, RULE_ID, "user-1") is None
