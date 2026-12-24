"""Tests for validate_v4_regression inspecting real BacktestResult payloads."""

from __future__ import annotations

from src.backtest.models import BacktestResult, ChangedRow, Direction
from src.contracts.rule import RuleVersion
from src.validation.validators import validate_v4_regression


def _rule() -> RuleVersion:
    return RuleVersion(
        rule_id="RULE-MSE-COLLATERAL-01",
        version=8,
        status="draft",
        description="Updated MSE collateral threshold",
        dsl=(
            "IF borrower_class == 'MSE' AND facility_amount > 2500000 "
            "THEN require_collateral = TRUE"
        ),
        source_circular="RBI/2026-27/12",
        source_quote="collateral free loans up to 25 lakh",
        created_at="2026-12-24T00:00:00+00:00",
        created_by="admin:me",
    )


def _backtest(
    *,
    rows: int = 120,
    changed: int = 5,
    self_test_passed: bool = True,
    indeterminate: int = 0,
    direction: Direction | None = None,
    sample_changed: list[ChangedRow] | None = None,
) -> BacktestResult:
    return BacktestResult(
        rule_id="RULE-MSE-COLLATERAL-01",
        version=8,
        compared_with=7,
        self_test_passed=self_test_passed,
        rows=rows,
        changed=changed,
        changed_pct=round((changed / rows) * 100, 2) if rows else 0.0,
        indeterminate=indeterminate,
        direction=direction or Direction(looser=changed),
        sample_changed=sample_changed or [],
        affected_customers=changed,
        affected_applications=changed,
        ran_at="2026-12-24T00:00:00+00:00",
        history_manifest="data/history/MANIFEST.md",
    )


def test_clean_backtest_passes_and_reports_replayed_count():
    res = validate_v4_regression(_rule(), _backtest(rows=120, changed=5))
    assert res.validator == "V4_regression"
    assert res.passed is True
    assert "120 rows" in res.reason
    assert "no regressions" in res.reason


def test_backtest_with_regression_fails_and_names_issues():
    bad_row = ChangedRow(
        application_id="APP-42",
        customer_id="CUST-10002",
        decided_at="2026-12-01",
        before="collateral_free",
        after="indeterminate",
        direction="unclassified",
        reason="missing field",
        application={},
    )
    res = validate_v4_regression(
        _rule(),
        _backtest(
            rows=100,
            changed=4,
            self_test_passed=False,
            indeterminate=1,
            direction=Direction(stricter=2, looser=1, unclassified=1),
            sample_changed=[bad_row],
        ),
    )
    assert res.validator == "V4_regression"
    assert res.passed is False
    assert "self_test_failed" in res.reason
    assert "indeterminate=1" in res.reason
    assert "unclassified=1" in res.reason
    assert "mixed_direction(stricter=2,looser=1)" in res.reason
    assert "APP-42" in res.reason


def test_malformed_backtest_returns_none_not_pass():
    for bad in (object(), {"rows": 10}, "not-a-backtest"):
        res = validate_v4_regression(_rule(), bad)  # type: ignore[arg-type]
        assert res.validator == "V4_regression"
        assert res.passed is None
        assert "backtest_unreadable" in res.reason
