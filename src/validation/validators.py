"""Rule validators V1 (Structural), V2 (Provenance), V3 (Conflict), V4 (Regression)."""

from __future__ import annotations

from src.backtest.models import BacktestResult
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
    rule: RuleVersion,
    backtest_result: BacktestResult | None = None,
) -> ValidationResult:
    """V4: inspect a typed ``BacktestResult`` and report regressions honestly.

    - ``passed=None`` when ``backtest_result`` is missing or not a ``BacktestResult``.
    - ``passed=False`` when the self-test failed, any row was indeterminate, or
      any unclassified / mixed-direction regression occurred, naming them in ``reason``.
    - ``passed=True`` only when there are no regressions, stating how many rows
      were replayed in ``reason``.
    """
    if backtest_result is None:
        return ValidationResult(
            validator="V4_regression",
            passed=None,
            reason="backtest_unavailable",
        )
    if not isinstance(backtest_result, BacktestResult):
        return ValidationResult(
            validator="V4_regression",
            passed=None,
            reason=(
                "backtest_unreadable: expected BacktestResult, "
                f"got {type(backtest_result).__name__}."
            ),
        )

    issues: list[str] = []
    if not backtest_result.self_test_passed:
        issues.append("self_test_failed")
    if backtest_result.indeterminate > 0:
        issues.append(f"indeterminate={backtest_result.indeterminate}")
    if backtest_result.direction.unclassified > 0:
        issues.append(f"unclassified={backtest_result.direction.unclassified}")
    if backtest_result.direction.stricter > 0 and backtest_result.direction.looser > 0:
        issues.append(
            f"mixed_direction(stricter={backtest_result.direction.stricter},"
            f"looser={backtest_result.direction.looser})"
        )

    if issues:
        sample_ids = [
            row.application_id
            for row in backtest_result.sample_changed
            if row.direction == "unclassified" or row.after == "indeterminate"
        ]
        detail = "; ".join(issues)
        if sample_ids:
            detail += f" (samples: {', '.join(sample_ids[:5])})"
        return ValidationResult(
            validator="V4_regression",
            passed=False,
            reason=f"Backtest over {backtest_result.rows} rows found regression(s): {detail}.",
        )

    return ValidationResult(
        validator="V4_regression",
        passed=True,
        reason=(
            f"Backtest replayed {backtest_result.rows} rows with no regressions "
            f"(changed={backtest_result.changed}, indeterminate=0)."
        ),
    )
