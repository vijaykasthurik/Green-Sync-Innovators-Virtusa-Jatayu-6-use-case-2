"""Deterministic draft rule writer (Milestone 3).

NO MODEL IS CALLED HERE. Drafts are built strictly from typed fields on
``Obligation`` and the parent ``RuleVersion`` — never by parsing free text from
``ChangeIntent``.
"""

from __future__ import annotations

import re
from typing import Any

from src.checks.c3_comparator import normalise_amount
from src.checks.c5_diff import _extract_dsl_threshold
from src.contracts.obligation import Obligation, ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion

_NUMERIC_CMP_RE = re.compile(
    r"(?P<field>[a-zA-Z_][a-zA-Z0-9_]*)\s*(?P<op><=|>=|<|>|==|!=)\s*"
    r"(?P<curr>₹|rs\.?|inr)?\s*(?P<val>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<scale>lakh|lakhs|crore|crores|%|days))?",
    re.IGNORECASE,
)


def _format_threshold_value(t: ThresholdSpec) -> str:
    norm = normalise_amount(t.value, t.unit)
    if isinstance(norm, float) and norm.is_integer():
        return str(int(norm))
    return str(norm)


def _canonical_op(cmp_val: str) -> str:
    return {"max": "<=", "min": ">=", "exact": "=="}.get(cmp_val, cmp_val)


def draft_from_change_intent(
    intent: Any,
    obligation: Obligation,
    parent: RuleVersion,
    *,
    created_at: str,
    created_by: str,
) -> RuleVersion:
    """Create a deterministic draft ``RuleVersion`` from a verified ``Obligation``."""
    if obligation.threshold is None:
        raise ValueError("Cannot draft rule: obligation.threshold is required.")
    if not (obligation.quote or "").strip():
        raise ValueError("Cannot draft rule: obligation.quote is required.")
    if not (parent.dsl or "").strip():
        raise ValueError("Cannot draft rule: parent.dsl is required.")

    t = obligation.threshold
    op = _canonical_op(t.comparator)
    val_str = _format_threshold_value(t)
    unit_prefix = "INR " if (t.unit or "").upper() == "INR" else ""

    m = _NUMERIC_CMP_RE.search(parent.dsl)
    if not m:
        raise ValueError(
            f"Cannot draft rule: no numeric threshold clause found in parent DSL: {parent.dsl!r}"
        )

    field = m.group("field")
    replacement = f"{field} {op} {unit_prefix}{val_str}"
    new_dsl = parent.dsl[: m.start()] + replacement + parent.dsl[m.end() :]

    parsed_back = _extract_dsl_threshold(new_dsl)
    if parsed_back is None:
        raise ValueError(f"Draft DSL failed round-trip parse check: {new_dsl!r}")

    expected_num = normalise_amount(t.value, t.unit)
    actual_num = normalise_amount(parsed_back.value, parsed_back.unit or t.unit)
    if expected_num != actual_num:
        raise ValueError(
            f"Draft DSL threshold round-trip mismatch: expected {expected_num}, got {actual_num}"
        )

    return RuleVersion(
        rule_id=parent.rule_id,
        version=parent.version + 1,
        status=RuleStatus.DRAFT,
        description=obligation.subject,
        dsl=new_dsl,
        action=obligation.action,
        subject=obligation.subject,
        document_id=parent.document_id,
        keywords=list(parent.keywords),
        threshold=t,
        exceptions=list(obligation.exceptions),
        linked_policy_clause=parent.linked_policy_clause,
        effective_date=obligation.effective_date,
        last_changed=None,
        parent_version=parent.version,
        share=None,
        change_intent=getattr(intent, "intent_id", None),
        obligation=obligation.obligation_id,
        source_circular=obligation.document_id,
        source_quote=obligation.quote,
        created_at=created_at,
        created_by=created_by,
    )
