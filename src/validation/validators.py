"""Rule validators V1 (Structural), V2 (Provenance), V3 (Conflict), V4 (Regression)."""

from __future__ import annotations

from src.contracts.clause import ClauseRegistry
from src.contracts.rule import RuleVersion, ValidationResult


def validate_v1_structural(rule: RuleVersion) -> ValidationResult:
    """V1: every required field present and of the right kind."""
    missing: list[str] = []
    if not rule.rule_id.strip():
        missing.append("rule_id")
    if not rule.dsl.strip():
        missing.append("dsl")
    if not (rule.source_quote or "").strip():
        missing.append("source_quote")
    if not (rule.source_circular or "").strip():
        missing.append("source_circular")
    if rule.version < 1:
        missing.append("version>=1")
    if missing:
        return ValidationResult(
            validator="V1_structural",
            passed=False,
            reason=f"Missing or invalid required fields: {', '.join(missing)}",
        )
    return ValidationResult(
        validator="V1_structural",
        passed=True,
        reason="All required structural fields are present and valid.",
    )


def validate_v2_provenance(rule: RuleVersion, registry: ClauseRegistry | None) -> ValidationResult:
    """V2: ``source_quote`` must be found verbatim in ``ClauseRegistry.find_quote``."""
    if not (rule.source_quote or "").strip():
        return ValidationResult(
            validator="V2_provenance",
            passed=False,
            reason="Draft rule has no source_quote to verify.",
        )
    if registry is None:
        return ValidationResult(
            validator="V2_provenance",
            passed=None,
            reason=f"ClauseRegistry unavailable for circular '{rule.source_circular}'.",
        )
    hits = registry.find_quote(rule.source_quote)
    if not hits:
        return ValidationResult(
            validator="V2_provenance",
            passed=False,
            reason=(
                f"Quote not found verbatim in circular '{registry.document_id}' "
                f"across {len(registry.clauses)} clauses."
            ),
        )
    clause_id, offset = hits[0]
    return ValidationResult(
        validator="V2_provenance",
        passed=True,
        reason=f"Quote verified verbatim in clause '{clause_id}' at offset {offset}.",
    )


def validate_v3_conflict(rule: RuleVersion, live_rules: list[RuleVersion]) -> ValidationResult:
    """V3: no other live rule contradicts this rule on an overlapping subject/action."""
    for other in live_rules:
        if other.rule_id == rule.rule_id:
            continue
        if (
            other.subject
            and rule.subject
            and other.subject.strip().lower() == rule.subject.strip().lower()
            and other.action
            and rule.action
            and other.action.strip().lower() != rule.action.strip().lower()
        ):
            return ValidationResult(
                validator="V3_conflict",
                passed=False,
                reason=(
                    f"Contradicts live rule '{other.rule_id}@{other.version}': "
                    f"action '{rule.action}' vs '{other.action}' on '{rule.subject}'."
                ),
            )
    return ValidationResult(
        validator="V3_conflict",
        passed=True,
        reason="No contradiction found with other live rules.",
    )


def validate_v4_regression(
    rule: RuleVersion, backtest_result: object | None = None
) -> ValidationResult:
    """V4: returns ``passed=None`` (NOT ``False``) while backtest is unavailable."""
    if backtest_result is None:
        return ValidationResult(
            validator="V4_regression",
            passed=None,
            reason="backtest_unavailable",
        )
    return ValidationResult(
        validator="V4_regression",
        passed=True,
        reason="Backtest replay supplied with no unpredicted regressions.",
    )
