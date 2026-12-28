"""Rollout monitors. A monitor with nothing to measure says "unknown" and why, never green."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from src.backtest.effects import INDETERMINATE
from src.rollout.issues_adapter import IssueCheck, IssueStatus
from src.rollout.ledger import Ledger

# ---- bounds, in one place ----
# Share of decisions the rule could not make.
MAX_ERROR_RATE = 0.01
# Fewer comparisons than this say nothing about a rate.
MIN_COMPARISONS = 20
# How far the disagreement rate may move before it counts as rising rather than noise.
RISE_TOLERANCE = 0.05

Status = Literal["green", "red", "unknown"]
_ISSUE_COLOUR: dict[IssueStatus, Status] = {
    IssueStatus.CRITICAL_OPEN: "red",
    IssueStatus.NO_CRITICAL: "green",
    IssueStatus.UNKNOWN: "unknown",
}


class Monitor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    status: Status
    reason: str


def overall(monitors: list[Monitor]) -> Status:
    states = {m.status for m in monitors}
    if "red" in states:
        return "red"
    return "unknown" if "unknown" in states or not states else "green"


def read_monitors(
    ledger: Ledger, rule_id: str, version: int, since: str, issue: IssueCheck
) -> list[Monitor]:
    here = "FROM served_decisions WHERE rule_id = ? AND decided_at >= ?"
    key = (rule_id, since)
    served = ledger.count(f"SELECT COUNT(*) {here} AND version = ?", (*key, version))
    errors = ledger.count(
        f"SELECT COUNT(*) {here} AND version = ? AND outcome = ?", (*key, version, INDETERMINATE)
    )
    nothing = "no decisions have been made by this version at this stage yet"
    out = [
        Monitor(
            name="decisions",
            status="green" if served else "unknown",
            reason=f"{served} decisions at this stage" if served else nothing,
        ),
        Monitor(
            name="critical issues",
            status=_ISSUE_COLOUR[issue.status],
            reason=issue.reason,
        ),
    ]
    if served:
        out.append(
            Monitor(
                name="error rate",
                status="green" if errors / served <= MAX_ERROR_RATE else "red",
                reason=f"{errors} of {served} decisions could not be made",
            )
        )
    else:
        out.append(Monitor(name="error rate", status="unknown", reason=nothing))
    out.append(_disagreement(ledger, rule_id, version, since))
    return out


def _disagreement(ledger: Ledger, rule_id: str, version: int, since: str) -> Monitor:
    """Old and new versions are both evaluated for everyone while a rollout is partial.

    The rate since this stage began is compared with the rate before it: shadow plus any
    earlier stages.
    """
    name = "disagreement"
    pair = (
        "FROM served_decisions WHERE rule_id = ? AND live_version = ? AND other_effect IS NOT NULL"
    )
    differs = "AND effect != other_effect"
    key = (rule_id, version)
    shadow = "FROM shadow_evaluations WHERE rule_id = ? AND version = ?"

    now_n = ledger.count(f"SELECT COUNT(*) {pair} AND decided_at >= ?", (*key, since))
    now_d = ledger.count(f"SELECT COUNT(*) {pair} {differs} AND decided_at >= ?", (*key, since))
    was_n = ledger.count(f"SELECT COUNT(*) {pair} AND decided_at < ?", (*key, since))
    was_d = ledger.count(f"SELECT COUNT(*) {pair} {differs} AND decided_at < ?", (*key, since))
    was_n += ledger.count(f"SELECT COUNT(*) {shadow}", key)
    was_d += ledger.count(f"SELECT COUNT(*) {shadow} AND live_effect != shadow_effect", key)

    if now_n < MIN_COMPARISONS or was_n < MIN_COMPARISONS:
        few = (now_n, "at this stage") if now_n < MIN_COMPARISONS else (was_n, "before it")
        return Monitor(
            name=name,
            status="unknown",
            reason=f"only {few[0]} comparisons {few[1]}; {MIN_COMPARISONS} are needed",
        )
    now, was = now_d / now_n, was_d / was_n
    rising = now > was + RISE_TOLERANCE
    return Monitor(
        name=name,
        status="red" if rising else "green",
        reason=f"{100 * now:.1f}% of decisions differ from the previous version, "
        f"{'up from' if rising else 'against'} {100 * was:.1f}% before this stage",
    )


def get_monitors_summary() -> dict[str, Any]:
    """For the admin screens. See ``src/rollout/summary.py``."""
    from src.rollout.summary import monitors_summary

    return monitors_summary()
