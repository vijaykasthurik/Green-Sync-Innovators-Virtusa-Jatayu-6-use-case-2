from __future__ import annotations

import pytest

from src.contracts.rule import RuleStatus
from src.mockbank import app as bank
from src.mockbank import seed
from src.rollout.ledger import Ledger
from src.rules import evaluate as shared
from src.store.rules import RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, application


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
    moves = [e for e in env[0].list_audit(RULE_ID) if e["action"] == "rule.status.changed"]
    assert moves and all("NOT run" in e["detail"] for e in moves)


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
