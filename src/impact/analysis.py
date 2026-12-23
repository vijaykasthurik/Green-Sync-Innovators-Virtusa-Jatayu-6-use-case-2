"""Impact analysis: who a change affects, and the gate on the automatic path.

A blocked impact does not stop the work. The draft stays a draft and the admin sees why.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.backtest.models import BacktestResult, Direction

# ---- the limits, in one place ----
# More than a quarter of past decisions changing is a new policy, not an adjustment.
MAX_CHANGED_PCT = 25.0
# Above this many customers the change needs its own communication plan.
MAX_AFFECTED_CUSTOMERS = 10_000
# Moving a threshold moves decisions one way. Both ways at once means the draft is wrong.
REQUIRE_SINGLE_DIRECTION = True


class ImpactResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int
    affected_customers: int
    affected_applications: int
    changed_pct: float
    segments: dict[str, dict[str, int]] = Field(default_factory=dict)
    direction: Direction
    gate: Literal["passed", "blocked"]
    blocked_by: str | None = None  # a sentence for a person, never a code


def analyse_impact(backtest: BacktestResult) -> ImpactResult:
    d = backtest.direction
    reasons: list[str] = []
    if backtest.changed_pct > MAX_CHANGED_PCT:
        reasons.append(f"changed_pct {backtest.changed_pct} exceeds {MAX_CHANGED_PCT}")
    if backtest.affected_customers > MAX_AFFECTED_CUSTOMERS:
        reasons.append(
            f"affected_customers {backtest.affected_customers} exceeds {MAX_AFFECTED_CUSTOMERS}"
        )
    if REQUIRE_SINGLE_DIRECTION and d.stricter and d.looser:
        reasons.append(f"decisions moved both ways: {d.stricter} stricter and {d.looser} looser")
    if REQUIRE_SINGLE_DIRECTION and d.unclassified:
        reasons.append(f"{d.unclassified} changed decisions cannot be called stricter or looser")
    return ImpactResult(
        rule_id=backtest.rule_id,
        version=backtest.version,
        affected_customers=backtest.affected_customers,
        affected_applications=backtest.affected_applications,
        changed_pct=backtest.changed_pct,
        segments=backtest.segments,
        direction=d,
        gate="blocked" if reasons else "passed",
        blocked_by="; ".join(reasons) or None,
    )
