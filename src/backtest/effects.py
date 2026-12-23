"""What a decision *did*, in a form two rule versions can be compared on.

``Decision.outcome`` names only the left-hand side of the rule's THEN clause. Two versions
that say ``sanction_sla_days = 14`` and ``sanction_sla_days = 21`` therefore return the same
outcome, and comparing outcomes alone would report "nothing changed". The effect text (the
whole THEN clause, taken from the rule by the existing DSL parser) closes that gap.
"""

from __future__ import annotations

import re
from typing import Any

from src.checks.c5_diff import _extract_dsl_parts, _extract_dsl_threshold
from src.contracts.rule import Decision, RuleVersion

INDETERMINATE = "indeterminate"
NO_MATCH = "no_match"

# "Near the threshold" everywhere in this branch: within 20 percent either side.
BOUNDARY_BAND = 0.20
AMOUNT_FIELD = "facility_amount"


def effect_of(rule: RuleVersion, decision: Decision) -> str | None:
    """The THEN clause that took effect, or None when the rule did not take effect."""
    if not decision.matched or decision.outcome == INDETERMINATE:
        return None
    _, then = _extract_dsl_parts(rule.dsl)
    return re.sub(r"\s+", " ", then).strip()


def label_of(rule: RuleVersion, decision: Decision) -> str:
    """One comparable label: the effect, or the reserved outcome when there is none."""
    return effect_of(rule, decision) or decision.outcome


def amount_threshold(rule: RuleVersion) -> float | None:
    """The rule's money threshold, or None when it does not test an amount."""
    t = _extract_dsl_threshold(rule.dsl)
    if t is None or (t.unit or "INR").upper() != "INR" or AMOUNT_FIELD not in rule.dsl:
        return None
    return float(t.value)


def in_boundary_band(application: dict[str, Any], thresholds: list[float]) -> bool:
    amount = application.get(AMOUNT_FIELD)
    if amount is None:
        return False
    return any(abs(float(amount) - t) <= BOUNDARY_BAND * t for t in thresholds)
