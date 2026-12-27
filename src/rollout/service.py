"""Moving a rule through the rollout, and taking it back.

The stage IS the live version's ``share`` in the rule store. Nothing here keeps a copy of it,
and nothing here moves it on its own: every change is one call by one named admin.

Going up is gated. Coming down, and rolling back, are not.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import gate2_state
from src.rollout.cohorts import DEMO_COHORTS, STAGES, next_stage
from src.rollout.issues_adapter import IssueCheck, IssueStatus, check_issues
from src.rollout.ledger import Ledger, event
from src.rollout.lifecycle_store import UNAVAILABLE, require_rollout_store, supports_rollout
from src.rollout.monitors import Monitor, Status, overall, read_monitors
from src.shadow.service import shadow_result
from src.store.rules import GateBlocked, NotAuthorised, RuleStore

log = logging.getLogger("rollout")

# The least time a stage must have been running before the next one. It only ever refuses;
# reaching it changes nothing by itself. A demonstration may shorten it, and a bank would
# lengthen it to days, with this variable. Every other check still applies.
STAGE_SECONDS_VAR = "ROLLOUT_MIN_STAGE_SECONDS"
DEFAULT_STAGE_SECONDS = 120


def min_stage_seconds() -> int:
    """Read on every use. A value that is not a whole number of 0 or more is not obeyed."""
    raw = os.environ.get(STAGE_SECONDS_VAR, "").strip()
    if not raw:
        return DEFAULT_STAGE_SECONDS
    if raw.isascii() and raw.isdigit() and len(raw) <= 7:
        return int(raw)
    log.warning("%s is not a whole number; using %s", STAGE_SECONDS_VAR, DEFAULT_STAGE_SECONDS)
    return DEFAULT_STAGE_SECONDS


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
    rollback_to: int | None  # what a rollback would restore, also while a candidate waits
    cohort: list[str]
    monitors: list[Monitor]
    monitors_overall: Status
    armed: bool
    armed_reason: str | None
    available: bool  # false when the rule store cannot carry a rollout yet
    unavailable_reason: str | None = None
    min_stage_seconds: int  # shown, so a shortened demonstration cannot pass for the real thing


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
            "rule.imported",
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


def _source_run_incomplete_reason(rule: RuleVersion) -> str | None:
    """Block promotion to live when the rule was drafted from an incomplete extraction."""
    if not rule.source_run:
        return None
    failed_pages: list[int] = []
    incomplete = False
    try:
        from src.api.storage import RunPaths
        from src.db.stores.factory import get_stores
        from src.report.store import RunStore

        stores = get_stores()
        art = stores.runs.get_artifact(rule.source_run) if stores.runs is not None else None
        if art is None:
            store_file = RunPaths(rule.source_run).run_store_file()
            if store_file is not None:
                loaded = RunStore(runs_dir=store_file.parent).load(
                    str(rule.source_run)
                )
                if loaded is not None:
                    incomplete = bool(loaded.extraction_incomplete)
                    if loaded.document_record is not None:
                        failed_pages = list(loaded.document_record.failed_pages or [])
        else:
            incomplete = bool(art.get("extraction_incomplete"))
            doc_rec = art.get("document_record") or {}
            failed_pages = [int(p) for p in (doc_rec.get("failed_pages") or [])]
    except Exception:
        return None
    if incomplete or failed_pages:
        pages_txt = ", ".join(str(p) for p in failed_pages) if failed_pages else "unknown"
        return (
            f"source extraction for run {rule.source_run} was incomplete "
            f"(unreadable pages: {pages_txt}); rules from incomplete extractions cannot reach live"
        )
    return None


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
        incomplete_why = _source_run_incomplete_reason(rule)
        if incomplete_why:
            return incomplete_why
        return next((w for w in _promotion_blocks(store, ledger, rule).values() if w), None)
    if stage == 0:
        # Stopped at zero: nobody receives the version, so there is no traffic to judge.
        return None
    since = _stage_since(store, rule)
    left = datetime.fromisoformat(since) + timedelta(seconds=min_stage_seconds()) - now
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
    worst = issue
    live = store.get_live(rule_id)
    if live is not None and live.version != rule.version:
        # A new candidate is waiting, but a rollback acts on the live version.
        on_live = check_issues(rule_id, live.version)
        worst = on_live if on_live.status is IssueStatus.CRITICAL_OPEN else issue
    armed = worst.status is IssueStatus.CRITICAL_OPEN
    available = supports_rollout(store)
    upcoming = next_stage(stage)
    monitors: list[Monitor] = []
    previous: RuleVersion | None = None
    can_restore = live is not None and available
    restorable = require_rollout_store(store).previous_stable(rule_id) if can_restore else None
    if rule.status == RuleStatus.LIVE:
        since = _stage_since(store, rule)
        monitors = read_monitors(ledger, rule_id, rule.version, since, issue)
        previous = restorable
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
        rollback_to=restorable.version if restorable else None,
        cohort=DEMO_COHORTS[max(s for s in STAGES if s <= stage)],
        monitors=monitors,
        monitors_overall=overall(monitors),
        armed=armed,
        armed_reason=worst.reason if armed else None,
        available=available,
        unavailable_reason=None if available else UNAVAILABLE,
        min_stage_seconds=min_stage_seconds(),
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
        # Written first: if what was checked cannot be recorded, nobody moves up.
        ledger.write(
            event(
                rule_id,
                rule.version,
                "rollout.checked",
                "ok",
                actor,
                from_stage=current,
                to_stage=stage,
                issues=issue.reason,
                min_stage_seconds=min_stage_seconds(),
            )
        )
        if rule.status == RuleStatus.SHADOW:
            incomplete_why = _source_run_incomplete_reason(rule)
            if incomplete_why:
                raise GateBlocked("complete_extraction", incomplete_why)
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


def rollout_event(
    state: RolloutState, change: str, *, restored: RuleVersion | None = None
) -> dict[str, Any]:
    """What the screens are told after a change. Names match ``RolloutStripState`` in the web app.

    After a rollback the version shown is the restored one, not a candidate still in shadow.
    """
    stage = state.stage if restored is None else (100 if restored.share is None else restored.share)
    shown = [] if restored else [m for m in state.monitors if m.status == state.monitors_overall]
    return {
        "type": f"rollout.{change}",
        "ruleId": state.rule_id,
        "version": restored.version if restored else state.version,
        "stage": stage,
        "userCount": len(DEMO_COHORTS[max(s for s in STAGES if s <= stage)]),
        "monitorName": shown[0].name if shown else "Rollout monitor",
        "monitorState": state.monitors_overall if shown else "unknown",
        "rolledBackToVersion": restored.version if restored else None,
    }


def get_active_rollout_summary() -> dict[str, Any]:
    """For the admin screens. See ``src/rollout/summary.py``."""
    from src.rollout.summary import rollout_summary

    return rollout_summary()
