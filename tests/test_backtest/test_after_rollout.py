"""A rule can be backtested again after a new version has gone live. Real rule store throughout."""

from __future__ import annotations

import pytest

from src.backtest.service import HistoryOutdated, latest_scoring, score_draft, served_history
from src.contracts.rule import RuleStatus
from src.mockbank import app as bank
from src.mockbank import seed
from src.mockbank.history import known_versions
from src.rollout.ledger import Ledger
from src.store.rules import RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, application

GATES = dict.fromkeys(
    ("validators", "backtest", "selftest", "impact", "gate2", "shadow_coverage",
     "no_unexplained_disagreement"), True)  # fmt: skip


@pytest.fixture()
def env(tmp_path):
    """Version 7 decided the committed history. Version 8 has since replaced it for everyone."""
    store, ledger = RuleStore(tmp_path / "rules.db"), Ledger(tmp_path / "life.db")
    seed.import_baseline(store, actor="a")
    old = known_versions(RULE_ID)[-1]
    for version, limit in ((8, 10 * LAKH), (9, 12 * LAKH)):
        store.create_draft(
            old.model_copy(update={
                "version": version, "status": RuleStatus.DRAFT, "share": None,
                "dsl": old.dsl.replace("500000", str(limit)), "threshold": None}),
            actor="a",
        )  # fmt: skip

    def to(version, status, **kw):
        store.set_status(
            RULE_ID, version, status, actor="a", actor_role="admin", gates_passed=GATES, **kw
        )

    to(8, RuleStatus.SHADOW)
    to(7, RuleStatus.RETIRED, allow_supersede=True)
    to(8, RuleStatus.LIVE, share=100)
    yield store, ledger
    ledger.close()


def test_a_live_version_that_has_decided_nothing_is_refused_with_its_own_error(env):
    with pytest.raises(HistoryOutdated, match="Version 8 is live but has not decided any") as err:
        score_draft(*env, RULE_ID, 9, actor="a")
    assert "Try again once the bank has used it" in str(err.value)
    assert latest_scoring(env[1], RULE_ID, 9) is None


def test_the_next_draft_is_scored_once_the_new_version_has_decided(env):
    for i, lakh in enumerate((4, 11, 30), start=1):
        bank.decide(*env, RULE_ID, f"CUST-X{i}", application(i, lakh * LAKH))
    s = score_draft(*env, RULE_ID, 9, actor="a")
    assert s.self_test.passed and s.self_test.rows == 15_003
    assert s.backtest.compared_with == 8 and s.backtest.changed > 0
    assert s.backtest.direction.stricter == 0
    assert s.backtest.history_manifest.endswith("+3 served decisions, last 3")


def test_a_served_decision_that_does_not_replay_fails_the_self_test(env):
    bank.decide(*env, RULE_ID, "CUST-X1", application(1, 30 * LAKH))
    good, last = served_history(env[1], RULE_ID)
    assert (good[0]["decision"], good[0]["effect"], last) == (
        "require_collateral", "require_collateral = TRUE", 1)  # fmt: skip
    env[1].record("served_decisions", {
        "rule_id": RULE_ID, "version": 8, "live_version": 8, "subject": "CUST-X2",
        "outcome": "no_match", "effect": "no_match",
        "application": __import__("json").dumps(application(2, 30 * LAKH)),
        "decided_at": "2026-12-24T00:00:00+00:00"})  # fmt: skip
    s = score_draft(*env, RULE_ID, 9, actor="a")
    assert not s.self_test.passed and s.backtest is None
    assert s.self_test.first_disagreement.application_id == "APP-000002"


def test_a_person_without_a_customer_number_is_counted_by_their_own_id(env):
    bank.decide(*env, RULE_ID, "user-1", application(1, 6 * LAKH) | {"customer_id": None})
    assert served_history(env[1], RULE_ID)[0][0]["customer_id"] == "user-1"
