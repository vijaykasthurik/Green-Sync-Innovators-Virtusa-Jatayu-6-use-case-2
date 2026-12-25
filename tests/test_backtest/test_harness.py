from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.backtest.harness import SelfTestFailed, run_backtest, self_test
from src.contracts.obligation import Obligation, ThresholdSpec
from src.impact.analysis import analyse_impact
from src.mockbank.history import known_versions, load_history, rule_timeline
from src.rules.writer import DraftRefused, draft_from_change_intent
from tests.lifecycle_helpers import LAKH, application, history, recorded, rule

AMOUNTS = [k * LAKH for k in range(1, 51)]  # 1 to 50 lakh


def score(draft, live, rows, **kw):
    return run_backtest(draft, live, rows, history_manifest="test", **kw)


@pytest.mark.parametrize("rule_id", sorted(rule_timeline()))
def test_self_test_reproduces_the_committed_history(rule_id):
    versions = known_versions(rule_id)
    r = self_test(load_history(rule_id=rule_id), versions[-1], versions)
    assert r.passed and r.disagreements == 0, r.first_disagreement
    assert r.rows == 15_000


def test_one_corrupted_row_fails_and_is_named():
    live = rule()
    rows = history(live, AMOUNTS)
    rows[29]["decision"], rows[29]["effect"] = "no_match", None
    r = self_test(rows, live)
    assert not r.passed and r.disagreements == 1
    first = r.first_disagreement
    assert first.application_id == rows[29]["application_id"]
    assert (first.recorded_decision, first.replayed_decision) == ("no_match", "require_collateral")
    assert first.application_id in r.reason


def test_backtest_raises_when_the_self_test_fails():
    live = rule()
    rows = history(live, AMOUNTS)
    rows[0]["decision"] = "require_collateral"
    with pytest.raises(SelfTestFailed) as err:
        score(rule(2, 25 * LAKH), live, rows)
    assert err.value.result.first_disagreement.application_id == rows[0]["application_id"]


def test_history_without_the_live_version_or_with_an_unknown_one_is_refused():
    v1, v2 = rule(1), rule(2, 25 * LAKH)
    only_old = history(v1, AMOUNTS)
    assert "nothing to reproduce" in self_test(only_old, v2, [v1]).reason
    assert "nothing to reproduce" in self_test([], v1).reason
    mixed = only_old + [recorded(v2, application(99, 22 * LAKH))]
    assert "version 1" in self_test(mixed, v2).reason
    assert self_test(mixed, v2, [v1]).passed


def test_raising_a_threshold_moves_exactly_the_rows_between_one_way():
    live = rule()
    b = score(rule(2, 25 * LAKH), live, history(live, AMOUNTS))
    expected = {21 * LAKH, 22 * LAKH, 23 * LAKH, 24 * LAKH, 25 * LAKH}
    assert {c.application["facility_amount"] for c in b.sample_changed} == expected
    assert (b.changed, b.changed_pct, b.rows) == (5, 10.0, 50)
    assert (b.direction.stricter, b.direction.looser) == (0, 5)
    lowered = score(rule(2, 15 * LAKH), live, history(live, AMOUNTS))
    assert (lowered.direction.stricter, lowered.direction.looser) == (5, 0)


def test_an_identical_draft_changes_nothing_even_across_a_version_change():
    v1, v2 = rule(1), rule(2, 25 * LAKH)
    rows = history(v1, AMOUNTS) + history(v2, AMOUNTS)
    b = score(rule(3, 25 * LAKH), v2, rows, earlier_versions=[v1])
    assert b.changed == 0 and b.sample_changed == []


def test_a_changed_value_for_the_same_effect_is_not_reported_as_no_change():
    live = rule(dsl="IF facility_amount <= 100 THEN sanction_sla_days = 14")
    draft = live.model_copy(update={"version": 2, "dsl": live.dsl.replace("= 14", "= 21")})
    b = score(draft, live, history(live, [50, 150]))
    assert b.changed == 1 and b.direction.unclassified == 1
    assert b.transitions[0].after == "sanction_sla_days = 21"


def test_a_draft_that_cannot_decide_is_counted_as_such():
    live = rule()
    draft = rule(2, dsl="IF turnover > 5 THEN require_collateral = TRUE")
    b = score(draft, live, history(live, AMOUNTS))
    assert b.indeterminate == 50 and b.direction.unclassified == b.changed == 50
    assert analyse_impact(b).gate == "blocked"


def test_the_sample_shows_a_rare_movement_the_wrong_way():
    live = rule(threshold=10 * LAKH)
    draft = rule(2, dsl="IF facility_amount > 4000000 THEN require_collateral = TRUE")
    rows = history(live, AMOUNTS)
    rows.append(recorded(live, application(900, 45 * LAKH, borrower_class="Corporate")))
    b = score(draft, live, rows)
    assert (b.direction.stricter, b.direction.looser) == (1, 30)
    assert len(b.sample_changed) == 20
    assert "stricter" in {c.direction for c in b.sample_changed}


def test_a_draft_that_reverses_the_regulator_is_blocked():
    """A rule that DEMANDS collateral up to 20 lakh, when the circular forbids it, is stopped.

    The draft writer used to produce exactly this rule (docs/contracts/REQUESTS.md). It now
    refuses the obligation below, whose recorded action contradicts its own quote. People can
    still write such a rule by hand, so the backtest and the impact gate must keep catching it.
    """
    rule_id = "RULE-MSE-COLLATERAL-01"
    live = known_versions(rule_id)[-1]
    obligation = Obligation(
        obligation_id="O-1",
        document_id="CIRC-1",
        clause_id="C-1",
        quote="Banks shall not accept collateral security for loans up to Rs 20 lakh.",
        subject="Collateral",
        action="require",
        threshold=ThresholdSpec(value=20 * LAKH, unit="INR", comparator="<="),
    )
    with pytest.raises(DraftRefused, match="reads the other way"):
        draft_from_change_intent(
            SimpleNamespace(intent_id="I-1"), obligation, live, created_at="t", created_by="t"
        )
    reversed_dsl = live.dsl.replace("facility_amount > 500000", "facility_amount <= 2000000")
    assert reversed_dsl != live.dsl
    draft = live.model_copy(update={"version": live.version + 1, "dsl": reversed_dsl})
    b = score(draft, live, load_history(rule_id=rule_id))
    assert b.direction.stricter and b.direction.looser
    impact = analyse_impact(b)
    assert impact.gate == "blocked" and "moved both ways" in impact.blocked_by


def test_the_corrected_draft_only_moves_decisions_the_way_the_circular_says():
    rule_id = "RULE-MSE-COLLATERAL-01"
    live = known_versions(rule_id)[-1]
    obligation = Obligation(
        obligation_id="O-1",
        document_id="CIRC-1",
        clause_id="C-1",
        quote="Banks shall not accept collateral security for loans up to Rs 20 lakh.",
        subject="Collateral",
        action="prohibit",
        threshold=ThresholdSpec(value=20 * LAKH, unit="INR", comparator="<="),
    )
    draft = draft_from_change_intent(
        SimpleNamespace(intent_id="I-1"), obligation, live, created_at="t", created_by="t"
    )
    b = score(draft, live, load_history(rule_id=rule_id))
    assert b.direction.looser and not b.direction.stricter
