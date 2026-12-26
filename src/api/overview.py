# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""What needs a person now, across every check and every rule. Read only.

The home screens read these. Nothing here decides anything: whether a person may act is worked out
by the same code that later accepts or refuses the action.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.api import jobs, readmodels, rule_drafts, schemas
from src.api.auth import SessionCtx, current_session, user_names
from src.api.lifecycle import get_ledger, get_store
from src.backtest.service import latest_scoring
from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import LEGS, gate2_state
from src.rollout.cohorts import STAGES
from src.rollout.ledger import Ledger
from src.rollout.service import RolloutState, rollout_state, supports_rollout
from src.shadow.service import MIN_EVALUATIONS, shadow_result
from src.store.rules import RuleStore

router = APIRouter(prefix="/api/overview", tags=["overview"])


# ------------------------------------------------------------------ suggested changes


class ChangeRow(BaseModel):
    run_id: str
    run_name: str
    run_by: str
    run_by_me: bool
    finished_at: str | None = None
    change: schemas.ChangeOut
    # What an accepted change led to. None: it has not been accepted.
    draft: schemas.RuleDraftOut | None = None


class ChangeRows(BaseModel):
    items: list[ChangeRow]
    # Finished checks whose result could not be read. Their changes are missing from the list.
    unreadable: list[schemas.RunRef] = []


@router.get("/changes", response_model=ChangeRows)
def all_changes(ctx: SessionCtx = Depends(current_session)):
    """Every suggested change in every finished check, oldest check first."""
    out = ChangeRows(items=[])
    for job in sorted(jobs.list_jobs(), key=lambda j: j["created_at"]):
        if job["status"] != "succeeded":
            continue
        found = readmodels.changes(job["run_id"], job, ctx.user)
        if found is None:
            out.unreadable.append(
                schemas.RunRef(
                    run_id=job["run_id"],
                    display_name=job.get("display_name", ""),
                    created_at=job["created_at"],
                    status=job["status"],
                )
            )
            continue
        for change in found.items:
            draft = None
            if change.state == "approved":
                draft = rule_drafts.propose(job, change.id, user=ctx.user, accepted=True)
            out.items.append(
                ChangeRow(
                    run_id=job["run_id"],
                    run_name=job.get("display_name", ""),
                    run_by=job.get("created_by_name", ""),
                    run_by_me=job.get("created_by") == ctx.user.id,
                    finished_at=job.get("finished_at"),
                    change=change,
                    draft=draft,
                )
            )
    return out


# ------------------------------------------------------------------ the path of a rule version

# not_run: it has not happened. not_recorded: the version is past this point and there is no record
# of it, so nobody can say. working: under way. blocked: finished, and it stops the next step.
StepState = Literal["not_run", "not_recorded", "working", "done", "blocked", "refused"]


class Step(BaseModel):
    key: str  # draft, backtest, compliance, risk, it, shadow, stage-5 .. stage-100, rollback
    state: StepState
    note: str | None = None  # a sentence: why, or what came out
    at: str | None = None
    by: str | None = None


class RulePath(BaseModel):
    rule_id: str
    version: int
    status: str
    subject: str | None = None
    share: int | None = None
    created_at: str
    created_by: str
    created_by_me: bool
    current: str  # the key of the step this version stands at
    steps: list[Step]


class RulePaths(BaseModel):
    items: list[RulePath]


def _audit(store: RuleStore, rule_id: str) -> list[dict[str, Any]]:
    return [{**e, "detail": json.loads(e["detail"] or "{}")} for e in store.list_audit(rule_id)]


def _backtest_step(ledger: Ledger, rule: RuleVersion, past: bool) -> Step:
    scoring = latest_scoring(ledger, rule.rule_id, rule.version)
    if scoring is None:
        return Step(key="backtest", state="not_recorded" if past else "not_run")
    if scoring.backtest is None:
        note = scoring.self_test.reason
        return Step(key="backtest", state="refused", note=note, at=scoring.scored_at)
    why = [w for w in scoring.gates().values() if w]
    bt = scoring.backtest
    note = "; ".join(why) or f"{bt.changed} of {bt.rows} past decisions would change"
    return Step(
        key="backtest", state="blocked" if why else "done", note=note, at=scoring.scored_at
    )


def _signature_steps(ledger: Ledger, rule: RuleVersion, past: bool) -> Iterator[Step]:
    signed = {s.leg: s for s in gate2_state(ledger, rule.rule_id, rule.version).signatures}
    for leg in LEGS:
        s = signed.get(leg)
        if s is None:
            yield Step(key=leg, state="not_recorded" if past else "not_run")
        else:
            state: StepState = "done" if s.decision == "approve" else "refused"
            yield Step(key=leg, state=state, note=s.reason or None, at=s.signed_at, by=s.actor_name)


def _shadow_step(store: RuleStore, ledger: Ledger, rule: RuleVersion, past: bool) -> Step:
    result = shadow_result(store, ledger, rule.rule_id, rule.version)
    if rule.status == RuleStatus.SHADOW:
        state: StepState = "done" if result.coverage_met and not result.unexplained else "working"
        note = result.coverage_reason
        if result.unexplained:
            note = f"{result.unexplained} differences were not predicted by the backtest"
        elif not result.coverage_met:
            note = f"{result.evaluated} of at least {MIN_EVALUATIONS} evaluated: {note}"
        return Step(key="shadow", state=state, note=note)
    if past and not result.evaluated:
        return Step(key="shadow", state="not_recorded")
    if past:
        note = f"{result.evaluated} evaluated, {result.differed} differed"
        return Step(key="shadow", state="done", note=note)
    return Step(key="shadow", state="not_run")


def _stage_steps(rule: RuleVersion, audit: list[dict[str, Any]]) -> Iterator[Step]:
    moves = {
        e["detail"].get("to_share"): e
        for e in audit
        if e["version"] == rule.version and e["action"] in ("rollout.advance", "rollout.halt")
    }
    live = rule.status == RuleStatus.LIVE
    share = (100 if rule.share is None else rule.share) if live else 0
    for stage in (s for s in STAGES if s):
        move = moves.get(stage)
        key = f"stage-{stage}"
        if move:
            # Reached once, but the rollout may since have been taken back below it.
            state: StepState = "done" if stage <= share or not live else "not_run"
            note = None if state == "done" else "Reached earlier, then taken back"
            yield Step(key=key, state=state, note=note, at=move["ts"], by=move["actor"])
        elif live and stage <= share:
            yield Step(key=key, state="not_recorded")
        else:
            yield Step(key=key, state="not_run")


def rule_path(
    store: RuleStore, ledger: Ledger, rule: RuleVersion, viewer_id: str, names: dict[str, str]
) -> RulePath:
    audit = _audit(store, rule.rule_id)
    past_shadow = rule.status in (RuleStatus.LIVE, RuleStatus.RETIRED)
    past_draft = past_shadow or rule.status == RuleStatus.SHADOW
    back = next(
        (
            e
            for e in reversed(audit)
            if e["action"] == "rollout.rollback" and e["detail"].get("retired") == rule.version
        ),
        None,
    )
    steps = [
        Step(key="draft", state="done", at=rule.created_at, by=rule.created_by),
        _backtest_step(ledger, rule, past_draft),
        *_signature_steps(ledger, rule, past_shadow),
        _shadow_step(store, ledger, rule, past_shadow),
        *_stage_steps(rule, audit),
        Step(
            key="rollback",
            state="done" if back else "not_run",
            note=back["detail"].get("reason") if back else None,
            at=back["ts"] if back else None,
            by=back["actor"] if back else None,
        ),
    ]
    for step in steps:
        step.by = names.get(step.by or "", step.by)
    by_key = {s.key: s for s in steps}
    if back:
        current = "rollback"
    elif past_shadow:
        reached = [s for s in STAGES if s and by_key[f"stage-{s}"].state != "not_run"]
        current = f"stage-{reached[-1]}" if reached else "shadow"
    elif rule.status == RuleStatus.SHADOW:
        current = "shadow"
    else:
        order = ("backtest", *LEGS)
        refused = next((k for k in LEGS if by_key[k].state == "refused"), None)
        current = refused or next((k for k in order if by_key[k].state != "done"), "shadow")
    return RulePath(
        rule_id=rule.rule_id,
        version=rule.version,
        status=rule.status.value,
        subject=rule.subject or rule.description or None,
        share=rule.share,
        created_at=str(rule.created_at),
        created_by=names.get(rule.created_by, rule.created_by),
        created_by_me=rule.created_by == viewer_id,
        current=current,
        steps=steps,
    )


@router.get("/paths", response_model=RulePaths)
def rule_paths(
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    """Where each version stands: every open or live one, and each that was rolled back."""
    items = []
    names = user_names()
    for rule in store.list_by_status(*RuleStatus):
        path = rule_path(store, ledger, rule, ctx.user.id, names)
        if rule.status != RuleStatus.RETIRED or path.current == "rollback":
            items.append(path)
    items.sort(key=lambda p: p.created_at)
    return RulePaths(items=items)


# ------------------------------------------------------------------ every rollout


class Rollouts(BaseModel):
    items: list[RolloutState]


@router.get("/rollouts", response_model=Rollouts)
def all_rollouts(
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    """Every rule in shadow, partly rolled out, or live with a version to go back to."""
    can_go_back = supports_rollout(store)
    rule_ids = []
    for rule in store.list_by_status(RuleStatus.SHADOW, RuleStatus.LIVE):
        moving = rule.status == RuleStatus.SHADOW or rule.share not in (None, 100)
        if moving or (can_go_back and store.previous_stable(rule.rule_id) is not None):
            rule_ids.append(rule.rule_id)
    states = [rollout_state(store, ledger, r) for r in dict.fromkeys(rule_ids)]
    # A rule with an open critical issue comes first, then those still moving.
    states.sort(key=lambda s: (not s.armed, s.next_stage is None, s.rule_id))
    return Rollouts(items=states)
