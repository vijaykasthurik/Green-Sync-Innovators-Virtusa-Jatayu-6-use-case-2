"""Pure rule evaluation (Milestone 4).

NO database, NO clock, NO randomness. All four callers (backtest, shadow, mock
bank, rollout) invoke this single function.
"""

from __future__ import annotations

import re
from typing import Any

from src.checks.c5_diff import _extract_dsl_parts
from src.contracts.rule import Decision, RuleVersion

_CLAUSE_RE = re.compile(
    r"^\s*(?P<field>[a-zA-Z_][a-zA-Z0-9_]*)\s*"
    r"(?P<op><=|>=|!=|==|<|>|max|min|exact)\s*"
    r"(?P<raw>.+?)\s*$",
    re.IGNORECASE,
)
_THEN_EFFECT_RE = re.compile(
    r"^\s*(?P<effect>[a-zA-Z_][a-zA-Z0-9_]*)\s*(?:<=|>=|!=|==|=|<|>)\s*(?P<rhs>.+?)\s*$"
)


def _compare(left: Any, op: str, right: Any) -> bool:
    norm_op = {"max": "<=", "min": ">=", "exact": "=="}.get(op.lower(), op)
    if norm_op == "<":
        return left < right
    if norm_op == "<=":
        return left <= right
    if norm_op == ">":
        return left > right
    if norm_op == ">=":
        return left >= right
    if norm_op == "==":
        return left == right
    if norm_op == "!=":
        return left != right
    raise ValueError(f"Unsupported comparator: {op!r}")


def _parse_literal(raw: str) -> Any:
    s = raw.strip()
    if (s.startswith("'") and s.endswith("'")) or (s.startswith('"') and s.endswith('"')):
        return s[1:-1]
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    parts = s.replace(",", "").split()
    if len(parts) == 2 and parts[0].upper() in ("INR", "RS", "RS."):
        return float(parts[1])
    return float(s.replace(",", ""))


def _outcome_from_then(then_part: str) -> str | None:
    """Derive the normalised left-hand effect identifier from a THEN clause."""
    m = _THEN_EFFECT_RE.match(then_part or "")
    if not m:
        return None
    return m.group("effect").strip().lower()


def evaluate(rule: RuleVersion, application: dict[str, Any]) -> Decision:
    """Pure evaluation of a ``RuleVersion`` against a single application dict."""
    if rule.exceptions:
        exc_list = application.get("exceptions") or []
        for ex in rule.exceptions:
            if ex in exc_list:
                return Decision(
                    outcome="no_match",
                    rule_id=rule.rule_id,
                    rule_version=rule.version,
                    matched=False,
                    reason=f"Exception matched: {ex}",
                )

    cond_str, then_str = _extract_dsl_parts(rule.dsl or "")
    if cond_str is None:
        return Decision(
            outcome="indeterminate",
            rule_id=rule.rule_id,
            rule_version=rule.version,
            matched=False,
            reason=f"Rule DSL could not be parsed: {(rule.dsl or '')!r}",
        )

    clauses = [c.strip() for c in re.split(r"\s+AND\s+", cond_str, flags=re.IGNORECASE)]

    for clause in clauses:
        cm = _CLAUSE_RE.match(clause)
        if not cm:
            return Decision(
                outcome="indeterminate",
                rule_id=rule.rule_id,
                rule_version=rule.version,
                matched=False,
                reason=f"Unrecognised DSL condition: {clause!r}",
            )
        field = cm.group("field")
        op = cm.group("op")
        raw_val = cm.group("raw")

        if field not in application or application[field] is None:
            return Decision(
                outcome="indeterminate",
                rule_id=rule.rule_id,
                rule_version=rule.version,
                matched=False,
                reason=f"Missing required field '{field}' in application.",
            )

        app_val = application[field]
        rhs = _parse_literal(raw_val)

        # Check explicit unit mismatch when comparing numeric threshold field
        if (
            rule.threshold is not None
            and rule.threshold.unit
            and isinstance(rhs, (int, float))
            and application.get("currency")
            and application["currency"].upper() != rule.threshold.unit.upper()
            and field in ("facility_amount", "loan_amount", "amount")
        ):
            return Decision(
                outcome="indeterminate",
                rule_id=rule.rule_id,
                rule_version=rule.version,
                matched=False,
                reason=(
                    f"Unit mismatch: application has '{application['currency']}', "
                    f"rule expects '{rule.threshold.unit}'."
                ),
            )

        try:
            cmp_val = (
                float(app_val)
                if isinstance(rhs, (int, float)) and not isinstance(app_val, bool)
                else app_val
            )
            if not _compare(cmp_val, op, rhs):
                return Decision(
                    outcome="no_match",
                    rule_id=rule.rule_id,
                    rule_version=rule.version,
                    matched=False,
                    reason=f"Condition '{clause}' evaluated to False for {field}={app_val!r}.",
                )
        except (TypeError, ValueError) as exc:
            return Decision(
                outcome="indeterminate",
                rule_id=rule.rule_id,
                rule_version=rule.version,
                matched=False,
                reason=f"Could not evaluate '{clause}': {exc}",
            )

    outcome = _outcome_from_then(then_str)
    if outcome is None:
        return Decision(
            outcome="indeterminate",
            rule_id=rule.rule_id,
            rule_version=rule.version,
            matched=True,
            reason=f"Rule matched, but THEN clause could not be parsed: {then_str!r}",
        )

    return Decision(
        outcome=outcome,
        rule_id=rule.rule_id,
        rule_version=rule.version,
        matched=True,
        reason=f"All conditions matched: {cond_str}",
    )
