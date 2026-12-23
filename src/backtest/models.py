"""Results of a self-test and a backtest."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Disagreement(_Frozen):
    """One row the harness could not reproduce, in full, so it can be debugged."""

    application_id: str
    decided_at: str
    rule_version: int
    recorded_decision: str
    replayed_decision: str
    reason: str
    application: dict[str, Any]


class SelfTestResult(_Frozen):
    rule_id: str
    version: int
    passed: bool
    rows: int  # rows of this rule in the history
    disagreements: int
    first_disagreement: Disagreement | None = None
    reason: str


class Direction(_Frozen):
    """Which way decisions moved.

    stricter: the rule now takes effect where it did not (for a rule that permits something,
    the reverse). looser: it no longer does. unclassified: the change cannot be ordered, for
    example a different value for the same effect, or a row that can no longer be decided.
    """

    stricter: int = 0
    looser: int = 0
    unclassified: int = 0

    @property
    def is_single(self) -> bool:
        return self.unclassified == 0 and not (self.stricter and self.looser)


class Transition(_Frozen):
    """One kind of change the replay saw, and the range of amounts it was seen over."""

    before: str
    after: str
    count: int
    min_amount: float | None = None
    max_amount: float | None = None


class ChangedRow(_Frozen):
    application_id: str
    customer_id: str
    decided_at: str
    before: str
    after: str
    direction: str
    reason: str
    application: dict[str, Any]


class BacktestResult(_Frozen):
    rule_id: str
    version: int
    compared_with: int  # the live version the draft was measured against
    self_test_passed: bool
    rows: int
    changed: int
    changed_pct: float
    indeterminate: int  # rows the draft could not decide
    direction: Direction
    transitions: list[Transition] = Field(default_factory=list)
    sample_changed: list[ChangedRow] = Field(default_factory=list)
    affected_customers: int
    affected_applications: int
    segments: dict[str, dict[str, int]] = Field(default_factory=dict)
    ran_at: str
    history_manifest: str
