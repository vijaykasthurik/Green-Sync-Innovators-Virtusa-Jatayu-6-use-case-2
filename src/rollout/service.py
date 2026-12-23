"""Moving a rule through the rollout, and taking it back.

The stage IS the live version's ``share`` in the rule store. Nothing here keeps a copy of it,
and nothing here moves it on its own: every change is one call by one named admin.

Going up is gated. Coming down, and rolling back, are not.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import gate2_state
from src.rollout.cohorts import DEMO_COHORTS, STAGES, next_stage
from src.rollout.issues_adapter import IssueCheck, IssueStatus, check_issues
from src.rollout.ledger import Ledger
from src.rollout.lifecycle_store import UNAVAILABLE, require_rollout_store, supports_rollout
from src.rollout.monitors import Monitor, Status, overall, read_monitors
from src.shadow.service import shadow_result
from src.store.rules import NotAuthorised, RuleStore

# The least time a stage must have been running before the next one. It only ever refuses;
# reaching it changes nothing by itself. Two minutes suits a demonstration; a bank would
# use days.
MIN_STAGE_WINDOW = timedelta(minutes=2)


class StageRefused(Exception):
    """An upward move was refused. ``blocked_by`` is a sentence for the admin."""

    def __init__(self, blocked_by: str) -> None:
        self.blocked_by = blocked_by
        super().__init__(blocked_by)


class NothingToRollBack(Exception):
    """There is no earlier version to return to. A missing target, not a gate."""


class RolloutState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int | None  # the version being rolled out: a shadow candidate or the live one
    status: str | None
    stage: int
    stages: list[int] = Field(default_factory=lambda: list(STAGES))
    next_stage: int | None
    blocked_by: str | None  # why the next stage is refused right now
    previous_version: int | None
    cohort: list[str]
    monitors: list[Monitor]
    monitors_overall: Status
    armed: bool
    armed_reason: str | None
    available: bool  # false when the rule store cannot carry a rollout yet
    unavailable_reason: str | None = None


def _target(store: RuleStore, rule_id: str) -> tuple[RuleVersion, int]:
    """The version a stage change applies to, and the stage it is at."""
    live = store.get_live(rule_id)
    if live is not None and live.share not in (None, 100):
        return live, live.share
    waiting = [v for v in store.list_versions(rule_id) if v.status == RuleStatus.SHADOW]
    if waiting:
        return waiting[-1], 0
    if live is not None:
        return live, 100
    raise KeyError(rule_id)


def _stage_since(store: RuleStore, rule: RuleVersion) -> str:
    """When the current stage began, read from the rule store's own audit."""
    for e in reversed(store.list_audit(rule.rule_id)):
        if e["version"] == rule.version and e["action"] in (
            "rollout.advance",
            "rollout.halt",
            "rollout.rollback",
            "rule.status.changed",
        ):
            return e["ts"]
    return rule.created_at


def _require_admin(actor_role: str, what: str) -> None:
    if actor_role != "admin":
        raise NotAuthorised(f"Only an admin can {what}.")


def _promotion_blocks(store: RuleStore, ledger: Ledger, rule: RuleVersion) -> dict[str, str | None]:
    shadow = shadow_result(store, ledger, rule.rule_id, rule.version)
    return {
        "gate2": gate2_state(ledger, rule.rule_id, rule.version).blocked_by,
        "shadow_coverage": None if shadow.coverage_met else shadow.coverage_reason,
        "no_unexplained_disagreement": (
            f"{shadow.unexplained} shadow differences were not predicted by the backtest"
            if shadow.unexplained
            else None
        ),
    }


def _why_not_up(
    store: RuleStore,
    ledger: Ledger,
    rule: RuleVersion,
    stage: int,
    issue: IssueCheck,
    now: datetime,
) -> str | None:
    """The first reason the next stage is refused, or None."""
    if issue.blocks:
        return issue.reason  # an open critical issue, or no way to know
    if rule.status == RuleStatus.SHADOW:
        return next((w for w in _promotion_blocks(store, ledger, rule).values() if w), None)
    if stage == 0:
        # Stopped at zero: nobody receives the version, so there is no traffic to judge.
        return None
    since = _stage_since(store, rule)
    left = datetime.fromisoformat(since) + MIN_STAGE_WINDOW - now
    if left > timedelta(0):
        return f"stage {stage}% must run for {int(left.total_seconds()) + 1} more seconds"
    for m in read_monitors(ledger, rule.rule_id, rule.version, since, issue):
        if m.status != "green":
            return f"monitor '{m.name}' is {m.status}: {m.reason}"
    return None


def rollout_state(
    store: RuleStore, ledger: Ledger, rule_id: str, *, now: datetime | None = None
) -> RolloutState:
    rule, stage = _target(store, rule_id)
    issue = check_issues(rule_id, rule.version)
    armed = issue.status is IssueStatus.CRITICAL_OPEN
    available = supports_rollout(store)
    upcoming = next_stage(stage)
    monitors: list[Monitor] = []
    previous: RuleVersion | None = None
    if rule.status == RuleStatus.LIVE:
        since = _stage_since(store, rule)
        monitors = read_monitors(ledger, rule_id, rule.version, since, issue)
        previous = require_rollout_store(store).previous_stable(rule_id) if available else None
    blocked = None
    if upcoming is not None:
        blocked = _why_not_up(store, ledger, rule, stage, issue, now or datetime.now(UTC))
    return RolloutState(
        rule_id=rule_id,
        version=rule.version,
        status=rule.status.value,
        stage=stage,
        next_stage=upcoming,
        blocked_by=blocked,
        previous_version=previous.version if previous else None,
        cohort=DEMO_COHORTS[max(s for s in STAGES if s <= stage)],
        monitors=monitors,
        monitors_overall=overall(monitors),
        armed=armed,
        armed_reason=issue.reason if armed else None,
        available=available,
        unavailable_reason=None if available else UNAVAILABLE,
    )


def change_stage(
    store: RuleStore,
    ledger: Ledger,
    rule_id: str,
    stage: int,
    *,
    actor: str,
    actor_role: str,
    reason: str,
    now: datetime | None = None,
) -> RuleVersion:
    _require_admin(actor_role, "change the rollout stage")
    if stage not in STAGES:
        raise ValueError(f"The stage must be one of {', '.join(map(str, STAGES))}.")
    rule, current = _target(store, rule_id)
    rollout = require_rollout_store(store)
    if stage == current:
        raise StageRefused(f"the rollout is already at {stage}%")

    if stage > current:
        upcoming = next_stage(current)
        if stage != upcoming:
            raise StageRefused(f"stage {upcoming}% must come before {stage}%")
        issue = check_issues(rule_id, rule.version)
        blocked = _why_not_up(store, ledger, rule, current, issue, now or datetime.now(UTC))
        if blocked:
            raise StageRefused(blocked)
        if rule.status == RuleStatus.SHADOW:
            gates = _promotion_blocks(store, ledger, rule)
            return rollout.promote_candidate(
                rule_id,
                rule.version,
                share=stage,
                actor=actor,
                actor_role=actor_role,
                gates_passed={g: why is None for g, why in gates.items()},
                gates_source="server",
                reason=reason,
            )

    elif rollout.previous_stable(rule_id) is None:
        raise NothingToRollBack(
            f"{rule_id} has no earlier version, so nobody can be moved off version {rule.version}."
        )

    return rollout.set_share(
        rule_id,
        rule.version,
        share=stage,
        expected_share=rule.share,
        actor=actor,
        actor_role=actor_role,
        reason=reason,
    )


def rollback(
    store: RuleStore,
    rule_id: str,
    *,
    reason: str,
    actor: str,
    actor_role: str,
    issue_id: str | None = None,
) -> RuleVersion:
    """Return to the previous stable version. Consults no gate, monitor, validator or issue."""
    _require_admin(actor_role, "roll back a rule")
    rollout = require_rollout_store(store)
    if rollout.get_live(rule_id) is None:
        raise KeyError(rule_id)
    if rollout.previous_stable(rule_id) is None:
        raise NothingToRollBack(f"{rule_id} has no earlier version to return to.")
    return rollout.rollback_live(
        rule_id, actor=actor, actor_role=actor_role, reason=reason, issue_id=issue_id
    )


def get_active_rollout_summary() -> dict[str, Any]:
    """For the admin screens. See ``src/rollout/summary.py``."""
    from src.rollout.summary import rollout_summary

    return rollout_summary()
