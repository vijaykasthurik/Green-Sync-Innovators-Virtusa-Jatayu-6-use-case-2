from __future__ import annotations

import inspect

import pytest

from src.backtest.service import NotScorable, latest_scoring, score_draft
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.rule import RuleStatus
from src.mockbank import app as bank
from src.rollout.ledger import Ledger
from src.rollout.service import _promotion_blocks
from src.shadow import service as shadow
from src.store.rules import GateBlocked, NotAuthorised, RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, application, history, rule

QUOTE = "Banks shall not take collateral up to 25 lakh."


def registry():
    clause = Clause(
        clause_id="C-1", document_id="CIRC-1", heading_path=("A",), text=QUOTE, fragments=(),
        char_start=0, char_end=len(QUOTE), page_start=1, page_end=1,
    )  # fmt: skip
    return ClauseRegistry(document_id="CIRC-1", clauses=[clause], full_text=QUOTE)


@pytest.fixture()
def env(tmp_path):
    store, ledger = RuleStore(tmp_path / "rules.db"), Ledger(tmp_path / "life.db")
    live = rule(1)
    store.create_draft(live, actor="a")
    waived = dict.fromkeys(
        ("validators", "backtest", "selftest", "impact", "gate2", "shadow_coverage",
         "no_unexplained_disagreement"), True)  # fmt: skip
    for status in (RuleStatus.SHADOW, RuleStatus.LIVE):
        store.set_status(RULE_ID, 1, status, actor="a", actor_role="admin", gates_passed=waived)
    store.create_draft(rule(2, 25 * LAKH, source_quote=QUOTE), actor="a")
    yield store, ledger
    ledger.close()


ROWS = history(rule(1), [k * LAKH for k in range(1, 51)])


def score(env, **kw):
    return score_draft(
        *env, RULE_ID, 2, actor="a", **({"registry": registry(), "history": ROWS} | kw)
    )


def begin(env, role="admin"):
    return shadow.start_shadow(*env, RULE_ID, 2, actor="a", actor_role=role)


def serve(env, i, amount, **kw):
    return bank.decide(*env, RULE_ID, f"CUST-{i}", application(i, amount, **kw))


def test_shadow_needs_a_backtest_first(env):
    with pytest.raises(GateBlocked, match="not been backtested"):
        begin(env)


def test_a_validator_that_could_not_run_blocks_and_says_so(env):
    score(env, registry=None)
    with pytest.raises(GateBlocked, match="V2_provenance could not run") as err:
        begin(env)
    assert err.value.gate == "validators"


def test_a_refused_backtest_is_recorded_and_blocks(env):
    bad = [dict(r) for r in ROWS]
    bad[0]["decision"] = "require_collateral"
    s = score(env, history=bad)
    assert s.backtest is None and s.impact is None and not s.self_test.passed
    assert latest_scoring(env[1], RULE_ID, 2) == s
    with pytest.raises(GateBlocked):
        begin(env)


def test_only_allowed_roles_start_shadow_and_only_drafts_are_scored(env):
    score(env)
    with pytest.raises(NotAuthorised):
        begin(env, role="analyst")
    assert begin(env).status == RuleStatus.SHADOW
    with pytest.raises(NotScorable):
        score(env)


def test_the_shadow_result_is_recorded_but_never_given_to_the_borrower(env):
    score(env)
    begin(env)
    answer = serve(env, 1, 22 * LAKH)
    assert (answer.rule_version, answer.effect) == (1, "require_collateral = TRUE")
    r = shadow.shadow_result(*env, RULE_ID, 2)
    assert (r.evaluated, r.agreed, r.differed, r.unexplained) == (1, 0, 1, 0)
    d = r.differences[0]
    assert (d.live_effect, d.shadow_effect) == ("require_collateral = TRUE", "no_match")
    assert d.application["facility_amount"] == 22 * LAKH and d.predicted
    # All that comes back is whether it was kept, never what the candidate decided.
    assert answer.shadow_record == "saved"
    assert inspect.signature(shadow.observe).return_annotation == "ShadowRecord"


@pytest.mark.parametrize("ledger_down", [False, True])
def test_a_lost_evaluation_is_returned_and_blocks_until_decided_again(
    env, monkeypatch, ledger_down
):
    monkeypatch.setattr(shadow, "MIN_EVALUATIONS", 1)
    monkeypatch.setattr(shadow, "MIN_IN_BAND", 1)
    score(env)
    begin(env)
    assert shadow.shadow_result(*env, RULE_ID, 2).not_recorded == []  # nothing seen, nothing lost
    keep = env[1].record

    def fail(table, row):
        if table == "shadow_evaluations":
            raise OSError("disk full")
        keep(table, row)

    serve(env, 1, 22 * LAKH)
    with monkeypatch.context() as m:
        m.setattr(env[1], "record", fail)
        if ledger_down:  # not even the loss can be noted
            m.setattr(env[1], "write", fail)
        answer = serve(env, 2, 22 * LAKH)
    assert (answer.decision_record, answer.shadow_record) == ("saved", "failed")
    r = shadow.shadow_result(*env, RULE_ID, 2)
    assert (r.evaluated, r.not_recorded, r.coverage_met) == (1, ["APP-000002"], False)
    assert "could not be recorded" in r.coverage_reason
    assert serve(env, 2, 22 * LAKH).shadow_record == "saved"
    r = shadow.shadow_result(*env, RULE_ID, 2)
    assert r.not_recorded == [] and r.coverage_met


def test_a_difference_the_backtest_did_not_predict_is_unexplained(env):
    # The candidate also reads a field the history always had and live traffic may lack.
    store, ledger = env
    store.create_draft(
        rule(3, dsl="IF borrower_class == 'MSE' AND facility_amount > 2500000 "
             "AND purpose == 'business' THEN require_collateral = TRUE", source_quote=QUOTE),
        actor="a",
    )  # fmt: skip
    score_draft(store, ledger, RULE_ID, 3, actor="a", history=ROWS, registry=registry())
    shadow.start_shadow(store, ledger, RULE_ID, 3, actor="a", actor_role="admin")
    serve(env, 1, 30 * LAKH, purpose=None)
    r = shadow.shadow_result(store, ledger, RULE_ID, 3)
    assert r.unexplained == 1 and r.differences[0].shadow_effect == "indeterminate"
    blocks = _promotion_blocks(store, ledger, store.get_version(RULE_ID, 3))
    assert blocks["no_unexplained_disagreement"] == (
        "1 shadow differences were not predicted by the backtest"
    )
    with pytest.raises(GateBlocked) as err:  # and the real rule store refuses to make it live
        store.set_status(
            RULE_ID, 3, RuleStatus.LIVE, actor="a", actor_role="admin", share=100,
            gates_passed={"gate2": True, "shadow_coverage": True,
                          "no_unexplained_disagreement": blocks["no_unexplained_disagreement"]
                          is None},
        )  # fmt: skip
    assert err.value.gate == "no_unexplained_disagreement"


def test_coverage_names_what_is_missing_and_repeats_do_not_count(env, monkeypatch):
    monkeypatch.setattr(shadow, "MIN_EVALUATIONS", 4)
    monkeypatch.setattr(shadow, "MIN_IN_BAND", 2)
    score(env)
    begin(env)

    def result():
        return shadow.shadow_result(*env, RULE_ID, 2)

    assert not result().coverage_met
    for _ in range(5):
        serve(env, 1, 5 * LAKH)
    assert "1 of 4 applications evaluated" in result().coverage_reason
    for i in range(2, 6):
        serve(env, i, 5 * LAKH)
    r = result()
    assert not r.coverage_met and "0 of 2 applications near the threshold" in r.coverage_reason
    assert "evaluated" not in r.coverage_reason
    serve(env, 6, 20 * LAKH)
    serve(env, 7, 25 * LAKH)
    assert result().coverage_met


def test_the_borrower_still_gets_a_decision_when_recording_fails(env, monkeypatch):
    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr(env[1], "record", fail)
    assert serve(env, 1, 22 * LAKH).effect == "require_collateral = TRUE"
