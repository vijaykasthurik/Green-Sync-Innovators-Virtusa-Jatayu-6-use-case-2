"""Tests for ChangeIntent narratives built deterministically from structured diffs."""

from __future__ import annotations

from types import SimpleNamespace

from src.agents.a6_gap_analyst import A6GapAnalyst, _GapSummary
from src.checks.c5_diff import Difference, DiffReport


class _ReversedSummaryClient:
    """Test double simulating an LLM returning a backwards free-text narrative."""

    config = SimpleNamespace(model="alias_mid")

    def complete(self, system: str, user: str, *, schema=None):
        return (
            _GapSummary(summary="Removes the 3-month threshold"),
            SimpleNamespace(model="alias_mid"),
        )


def test_ch001_narrative_follows_structured_diff_never_reversed() -> None:
    report = DiffReport(
        circular_vs_policy=[
            Difference(
                field="threshold",
                kind="threshold_moved",
                left={"value": 3, "unit": "months", "comparator": "<="},
                right=None,
            )
        ],
        circular_vs_policy_status="compared",
    )
    analyst = A6GapAnalyst(client=_ReversedSummaryClient())
    intents = analyst.run("ob-5", report, policy_clause_id="POLICY::board-review")
    assert len(intents) == 1
    ci = intents[0]
    assert ci.current_state == "threshold=None"
    assert "Circular requires threshold ≤ 3 months" in ci.required_state
    assert "policy has no value" in ci.required_state
    assert "{" not in ci.required_state
    assert "from None" not in ci.required_state
    assert "to None" not in ci.required_state
    # Must NOT echo the reversed free-text summary.
    assert "Removes the 3-month threshold" not in ci.required_state


def test_narrative_when_circular_sets_no_value_never_says_to_none() -> None:
    report = DiffReport(
        circular_vs_policy=[
            Difference(
                field="threshold",
                kind="threshold_moved",
                left=None,
                right={"value": 2000000, "unit": "INR", "comparator": "<="},
            )
        ],
        circular_vs_policy_status="compared",
    )
    analyst = A6GapAnalyst(client=_ReversedSummaryClient())
    ci = analyst.run("ob-2", report, policy_clause_id="POLICY::collateral")[0]
    assert "Policy has threshold ≤ ₹20 lakh" in ci.required_state
    assert "circular sets no value" in ci.required_state
    assert "{" not in ci.current_state
    assert "{" not in ci.required_state
    assert "to None" not in ci.required_state
    assert "from None" not in ci.required_state


def test_multiple_diffs_all_appear_and_direction_is_mixed() -> None:
    report = DiffReport(
        circular_vs_rule=[
            Difference(
                field="action",
                kind="action_differs",
                left="prohibit",
                right="require",
            ),
            Difference(
                field="threshold",
                kind="threshold_moved",
                left={"value": 2000000, "unit": "INR", "comparator": "<="},
                right={"value": 500000, "unit": "INR", "comparator": ">"},
            ),
        ],
        circular_vs_rule_status="compared",
    )
    analyst = A6GapAnalyst(client=_ReversedSummaryClient())
    ci = analyst.run("ob-1", report, rule_id="RULE-MSE-COLLATERAL-01", rule_version="7")[0]
    assert "action=require" in ci.current_state
    assert "threshold=> ₹5 lakh" in ci.current_state
    assert "action=prohibit" in ci.required_state
    assert "threshold=≤ ₹20 lakh" in ci.required_state
    assert ci.direction == "mixed"
