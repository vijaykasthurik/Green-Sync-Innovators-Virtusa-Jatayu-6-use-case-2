from pathlib import Path

from src.agents.a1_extractor import ExtractedObligation
from src.checks.c1_grounding import ground
from src.checks.c3_comparator import compare
from src.checks.c5_diff import diff_forms, obligation_to_normalised
from src.contracts.obligation import ThresholdSpec
from tests.eval.run import load_gold, record_scoreboard, score_extraction
from tests.fixtures import load_registry


def test_gold_set_has_minimum_10_and_scores_offline(tmp_path: Path) -> None:
    gold = load_gold()
    assert len(gold) >= 10

    metrics = score_extraction(gold, gold)
    assert metrics.precision == 1.0
    assert metrics.recall == 1.0
    assert metrics.f1 == 1.0
    assert metrics.threshold_exact_match == 1.0

    sb_path = tmp_path / "scoreboard.jsonl"
    entry = record_scoreboard(sb_path, "run-001", "A1+C1+C3", metrics)
    assert entry.metrics.f1 == 1.0
    assert sb_path.exists()


def test_mutation_move_threshold_caught_by_c3_and_c5() -> None:
    gold = load_gold()
    ob = gold[0]  # ₹50 lakh threshold
    mutated = ob.model_copy(
        update={"threshold": ThresholdSpec(value=2000000, unit="INR", comparator="<=")}
    )

    diff = diff_forms(
        obligation_to_normalised(ob),
        obligation_to_normalised(ob),
        obligation_to_normalised(mutated),
    )
    assert diff.has_drift is True
    assert diff.policy_vs_rule[0].kind == "threshold_moved"

    cmp_res = compare(
        [ExtractedObligation.model_validate(ob.model_dump())],
        [ExtractedObligation.model_validate(mutated.model_dump())],
    )
    assert cmp_res.agree is False
    assert cmp_res.field_conflicts[0].field == "threshold"


def test_mutation_delete_exception_caught_by_c3_and_c5() -> None:
    gold = load_gold()
    ob_with_exc = next(g for g in gold if g.exceptions)
    mutated = ob_with_exc.model_copy(update={"exceptions": []})

    diff = diff_forms(
        obligation_to_normalised(ob_with_exc),
        obligation_to_normalised(ob_with_exc),
        obligation_to_normalised(mutated),
    )
    assert diff.has_drift is True
    assert diff.policy_vs_rule[0].kind == "exception_missing"


def test_mutation_swap_shall_for_may_caught_by_c1_and_c5() -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    original_quote = reg.clauses[0].text
    mutated_quote = original_quote.replace("shall not", "may not")

    assert ground(original_quote, reg).grounded is True
    assert ground(mutated_quote, reg).grounded is False

    gold = load_gold()
    ob = gold[0]  # action="prohibit"
    mutated_ob = ob.model_copy(update={"action": "permit"})
    diff = diff_forms(
        obligation_to_normalised(ob),
        obligation_to_normalised(ob),
        obligation_to_normalised(mutated_ob),
    )
    assert diff.has_drift is True
    assert diff.policy_vs_rule[0].kind == "action_differs"
