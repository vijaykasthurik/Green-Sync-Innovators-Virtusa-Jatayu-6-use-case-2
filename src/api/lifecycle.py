# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""Rule lifecycle endpoints: backtest, Gate 2, shadow, rollout and the mock bank.

The person acting is always the signed-in user. A request may name an ``actor``, but it must
be that same user: otherwise anyone could sign in somebody else's name.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.api import jobs
from src.api.admin import publish_admin_event
from src.api.auth import PROVIDER, SessionCtx, current_session, require
from src.api.lifecycle_artifact import ArtifactCopy, publish
from src.api.storage import ChainedLog, RunPaths, data_path, read_json
from src.backtest.service import (
    NotScorable,
    Scoring,
    latest_scoring,
    score_draft,
)
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import (
    Destination,
    Gate2State,
    Leg,
    SignatureRefused,
    gate2_state,
    revise_rejected,
    sign,
)
from src.issues.pg_store import (
    count_pg_issues_chain,
    issues_in_postgres,
    verify_pg_issues_chain,
)
from src.mockbank import app as bank
from src.mockbank.history import HistoryUnavailable
from src.rollout.cohorts import DEMO_USERS
from src.rollout.ledger import Ledger
from src.rollout.lifecycle_store import RolloutUnavailable
from src.rollout.pg_ledger import ledger_in_postgres, open_ledger
from src.rollout.service import (
    NothingToRollBack,
    RolloutState,
    StageRefused,
    change_stage,
    rollback,
    rollout_event,
    rollout_state,
)
from src.shadow.service import ShadowResult, shadow_result, start_shadow
from src.store.open_rules import (
    DUPLICATE_ERRORS,
    STORE_ERRORS,
    open_rule_store,
    rules_in_postgres,
)
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore

router = APIRouter(tags=["rule lifecycle"])


def _store() -> RuleStore:
    return open_rule_store(data_path("rules.sqlite3"))


def get_store() -> RuleStore:
    return _store()


def get_ledger() -> Iterator[Ledger]:
    ledger = open_ledger(data_path("lifecycle.db"))
    try:
        yield ledger
    finally:
        ledger.close()


def _problem(status: int, code: str, message: str, **more: Any) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message, **more})


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except KeyError as exc:
        raise _problem(404, "not_found", "This rule or version does not exist.") from exc
    except NotAuthorised as exc:
        raise _problem(403, "not_authorised", str(exc)) from exc
    except GateBlocked as exc:
        raise _problem(409, "blocked", str(exc), gate=exc.gate, blocked_by=str(exc)) from exc
    except StageRefused as exc:
        raise _problem(409, "blocked", exc.blocked_by, blocked_by=exc.blocked_by) from exc
    except (
        SignatureRefused,
        NotScorable,
        NothingToRollBack,
        IllegalTransition,
        bank.NoServingVersion,
    ) as exc:
        raise _problem(409, "refused", str(exc)) from exc
    except (RolloutUnavailable, HistoryUnavailable) as exc:
        raise _problem(503, "unavailable", str(exc)) from exc
    except ValueError as exc:
        raise _problem(422, "invalid", str(exc)) from exc


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Acted(_Body):
    actor: str | None = None

    def check_actor(self, ctx: SessionCtx) -> None:
        if self.actor is not None and self.actor not in (ctx.user.id, ctx.user.email):
            raise _problem(403, "actor_mismatch", "You can only act in your own name.")


class _Copied(BaseModel):
    # Whether the result also reached artifact.json. None on a read: nothing was attempted.
    artifact_copy: ArtifactCopy | None = None


class ScoringOut(Scoring, _Copied):
    pass


class ShadowOut(ShadowResult, _Copied):
    pass


class RolloutOut(RolloutState, _Copied):
    pass


# ------------------------------------------------------------------ backtest and impact

_CLAUSE_KEYS = set(Clause.model_fields) - {"document_id"}


def _registry_for(document_id: str | None) -> ClauseRegistry | None:
    """The circular's clauses, from a finished run that read it. None when no run has."""
    if not document_id:
        return None
    for job in jobs.list_jobs():
        art = read_json(RunPaths(job["run_id"]).artifact)
        if not art or (art.get("document_record") or {}).get("document_id") != document_id:
            continue
        return ClauseRegistry(
            document_id=document_id,
            clauses=[
                # The artifact adds display-only keys the strict Clause type does not have.
                Clause(document_id=document_id, **{k: c[k] for k in _CLAUSE_KEYS if k in c})
                for c in (art.get("clauses") or {}).values()
            ],
            full_text=art.get("registry_full_text") or "",
        )
    return None


@router.post("/api/backtest/{rule_id}/{version}", response_model=ScoringOut)
def run_scoring(
    rule_id: str,
    version: int,
    ctx: SessionCtx = Depends(require("analyst")),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        draft = store.get_version(rule_id, version)
        if draft is None:
            raise KeyError(rule_id)
        scoring = score_draft(
            store,
            ledger,
            rule_id,
            version,
            actor=ctx.user.id,
            registry=_registry_for(draft.source_circular),
            live_rules=store.list_by_status(RuleStatus.LIVE),
        )
    copied = publish(store, ledger, rule_id, version)
    return ScoringOut(**dict(scoring), artifact_copy=copied)


@router.get("/api/backtest/{rule_id}/{version}", response_model=ScoringOut)
def get_scoring(
    rule_id: str,
    version: int,
    ctx: SessionCtx = Depends(current_session),
    ledger: Ledger = Depends(get_ledger),
):
    found = latest_scoring(ledger, rule_id, version)
    if found is None:
        raise _problem(404, "not_run", "This version has not been backtested.")
    return found


# ------------------------------------------------------------------ gate 2


class SignRequest(_Acted):
    leg: Leg
    decision: Literal["approve", "reject"]
    reason: str = Field(default="", max_length=2000)
    destination: Destination | None = None


class Gate2Out(Gate2State, _Copied):
    blocked_by_text: str | None = None


def _gate2_out(state: Gate2State) -> Gate2Out:
    return Gate2Out(**state.model_dump(), blocked_by_text=state.blocked_by)


class BacktestSummary(BaseModel):
    """What a signer has to know about the backtest. The changed cases are not repeated here."""

    compared_with: int
    rows: int
    changed: int
    changed_pct: float
    indeterminate: int
    affected_customers: int
    affected_applications: int
    stricter: int
    looser: int
    unclassified: int
    ran_at: str
    blocked_by: list[str]  # why this version may not go to shadow yet; empty when it may


class Gate2WaitingItem(BaseModel):
    rule_id: str
    version: int
    status: str
    dsl: str
    live_dsl: str | None = None
    live_version: int | None = None
    action: str | None = None
    subject: str | None = None
    source_circular: str | None = None
    source_quote: str | None = None
    change_intent: str | None = None
    finding_id: str | None = None
    source_run: str | None = None
    created_at: str
    created_by: str
    has_backtest: bool
    backtest_summary: BacktestSummary | None = None
    backtest_refused: str | None = None  # it was run and gave no result, and this is why
    gate2: Gate2Out


class Gate2WaitingOut(BaseModel):
    items: list[Gate2WaitingItem]


def _backtest_summary(scoring: Scoring | None) -> BacktestSummary | None:
    if scoring is None or scoring.backtest is None:
        return None
    bt = scoring.backtest
    return BacktestSummary(
        **bt.model_dump(include=set(BacktestSummary.model_fields)),
        stricter=bt.direction.stricter,
        looser=bt.direction.looser,
        unclassified=bt.direction.unclassified,
        blocked_by=[why for why in scoring.gates().values() if why],
    )


@router.get("/api/gate2/waiting", response_model=Gate2WaitingOut)
def get_gate2_waiting(
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    """Read-only list of draft and shadow rule versions whose Gate 2 is still open."""
    from src.contracts.rule import RuleStatus

    with _errors():
        versions = store.list_by_status(RuleStatus.DRAFT, RuleStatus.SHADOW)
        items: list[Gate2WaitingItem] = []
        for rv in versions:
            state = gate2_state(ledger, rv.rule_id, rv.version)
            if state.status == "passed":
                continue
            live = store.get_live(rv.rule_id)
            scoring = latest_scoring(ledger, rv.rule_id, rv.version)
            items.append(
                Gate2WaitingItem(
                    rule_id=rv.rule_id,
                    version=rv.version,
                    status=rv.status.value,
                    dsl=rv.dsl,
                    live_dsl=live.dsl if live is not None else None,
                    live_version=live.version if live is not None else None,
                    action=rv.action,
                    subject=rv.subject,
                    source_circular=rv.source_circular,
                    source_quote=rv.source_quote,
                    change_intent=rv.change_intent,
                    finding_id=rv.finding_id,
                    source_run=rv.source_run,
                    created_at=str(rv.created_at),
                    created_by=rv.created_by,
                    has_backtest=scoring is not None and scoring.backtest is not None,
                    backtest_summary=_backtest_summary(scoring),
                    backtest_refused=(
                        scoring.self_test.reason if scoring and scoring.backtest is None else None
                    ),
                    gate2=_gate2_out(state),
                )
            )
        # Oldest first, so the version that has waited longest is the one a signer meets first.
        items.sort(key=lambda item: item.created_at)
        return Gate2WaitingOut(items=items)


@router.get("/api/gate2/{rule_id}/{version}", response_model=Gate2Out)
def get_gate2(
    rule_id: str,
    version: int,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        if store.get_version(rule_id, version) is None:
            raise KeyError(rule_id)
        return _gate2_out(gate2_state(ledger, rule_id, version))


@router.post("/api/gate2/{rule_id}/{version}/sign", response_model=Gate2Out)
def sign_gate2(
    rule_id: str,
    version: int,
    body: SignRequest,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    body.check_actor(ctx)
    with _errors():
        state = sign(
            store,
            ledger,
            rule_id,
            version,
            leg=body.leg,
            decision=body.decision,
            reason=body.reason,
            destination=body.destination,
            actor=ctx.user.id,
            actor_name=ctx.user.name,
            actor_role=ctx.user.role,
        )
    copied = publish(store, ledger, rule_id, version)
    return _gate2_out(state).model_copy(update={"artifact_copy": copied})


class RevisionChanges(_Body):
    """What changes in the new draft. Anything left out is carried over from the rejected one."""

    dsl: str | None = Field(default=None, min_length=1, max_length=4000)
    threshold: ThresholdSpec | None = None
    description: str | None = Field(default=None, max_length=2000)
    subject: str | None = Field(default=None, max_length=500)
    source_quote: str | None = Field(default=None, max_length=4000)
    source_circular: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _threshold_follows_the_rule(self) -> RevisionChanges:
        if self.dsl is None and self.threshold is not None:
            raise ValueError("A new threshold needs the new rule text as well.")
        return self

    def given(self) -> dict[str, Any]:
        given = self.model_dump(exclude_none=True)
        if self.dsl is not None:
            # The rejected draft's threshold describes its old text, so it is never carried over.
            given["threshold"] = self.threshold
        return given


class ReviseRequest(_Acted):
    changes: RevisionChanges = Field(default_factory=RevisionChanges)


@router.post("/api/gate2/{rule_id}/{version}/revise", response_model=RuleVersion, status_code=201)
def revise_gate2(
    rule_id: str,
    version: int,
    body: ReviseRequest,
    ctx: SessionCtx = Depends(require("analyst")),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    """Turn a rejected version into a new draft. The rejected version is not changed."""
    body.check_actor(ctx)
    with _errors():
        if store.get_version(rule_id, version) is None:
            raise KeyError(rule_id)
        try:
            return revise_rejected(
                store,
                ledger,
                rule_id,
                version,
                actor=ctx.user.id,
                actor_role=ctx.user.role,
                **body.changes.given(),
            )
        except DUPLICATE_ERRORS as exc:
            raise _problem(
                409, "version_exists", "Someone else just created the next version. Try again."
            ) from exc


# ------------------------------------------------------------------ shadow


@router.post("/api/shadow/{rule_id}/{version}/start", response_model=ShadowOut)
def begin_shadow(
    rule_id: str,
    version: int,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        start_shadow(store, ledger, rule_id, version, actor=ctx.user.id, actor_role=ctx.user.role)
        result = shadow_result(store, ledger, rule_id, version)
        state = rollout_state(store, ledger, rule_id)
    publish_admin_event(rollout_event(state, "shadow_started"))
    copied = publish(store, ledger, rule_id, version)
    return ShadowOut(**dict(result), artifact_copy=copied)


@router.get("/api/shadow/{rule_id}/{version}", response_model=ShadowOut)
def get_shadow(
    rule_id: str,
    version: int,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        return shadow_result(store, ledger, rule_id, version)


# ------------------------------------------------------------------ rollout


class StageRequest(_Acted):
    stage: int
    reason: str = Field(min_length=1, max_length=2000)


class RollbackRequest(_Acted):
    reason: str = Field(min_length=1, max_length=2000)
    issue_id: str | None = Field(default=None, max_length=100)


class CohortOut(BaseModel):
    rule_id: str
    stage: int
    users: list[str]


@router.get("/api/rollout/{rule_id}", response_model=RolloutOut)
def get_rollout(
    rule_id: str,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        return rollout_state(store, ledger, rule_id)


@router.get("/api/rollout/{rule_id}/cohort", response_model=CohortOut)
def get_cohort(
    rule_id: str,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    with _errors():
        state = rollout_state(store, ledger, rule_id)
    return CohortOut(rule_id=rule_id, stage=state.stage, users=state.cohort)


@router.patch("/api/rollout/{rule_id}/stage", response_model=RolloutOut)
def patch_stage(
    rule_id: str,
    body: StageRequest,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    body.check_actor(ctx)
    with _errors():
        changed = change_stage(
            store,
            ledger,
            rule_id,
            body.stage,
            actor=ctx.user.id,
            actor_role=ctx.user.role,
            reason=body.reason,
        )
        state = rollout_state(store, ledger, rule_id)
    publish_admin_event(rollout_event(state, "stage_changed"))
    copied = publish(store, ledger, rule_id, changed.version)
    return RolloutOut(**dict(state), artifact_copy=copied)


@router.post("/api/rollout/{rule_id}/rollback", response_model=RolloutOut)
def post_rollback(
    rule_id: str,
    body: RollbackRequest,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    body.check_actor(ctx)
    with _errors():
        before = store.get_live(rule_id)
        restored = rollback(
            store,
            rule_id,
            reason=body.reason,
            actor=ctx.user.id,
            actor_role=ctx.user.role,
            issue_id=body.issue_id,
        )
        state = rollout_state(store, ledger, rule_id)
    publish_admin_event(rollout_event(state, "rolled_back", restored=restored))
    copied = publish(store, ledger, rule_id, before.version) if before is not None else None
    return RolloutOut(**dict(state), artifact_copy=copied)


def rollback_for_issue(rule_id: str, reason: str, actor: str, issue_id: str) -> dict[str, Any]:
    """What the issue list calls when an admin chooses "roll back" on an issue.

    The issue route requires an admin session and passes the session user id as
    ``actor``. Re-check here that the named user is still an active admin.
    """
    user = PROVIDER.get(actor)
    if user is None or user.role != "admin":
        raise _problem(403, "not_authorised", "The person named is not an admin.")
    ledger = open_ledger(data_path("lifecycle.db"))
    try:
        ctx = SessionCtx(user=user, csrf="")
        body = RollbackRequest(reason=reason, issue_id=issue_id)
        return post_rollback(rule_id, body, ctx, _store(), ledger).model_dump(mode="json")
    finally:
        ledger.close()


# ------------------------------------------------------------------ audit


class ChainCheck(BaseModel):
    record: Literal["rules", "lifecycle", "issues"]
    verified: bool | None  # None: there is no such record yet, so nothing was checked
    events: int
    note: str | None = None


class LifecycleAuditOut(BaseModel):
    verified: bool  # every record that exists is intact, and at least one exists
    records: list[ChainCheck]


@router.get("/api/lifecycle/audit", response_model=LifecycleAuditOut)
def get_lifecycle_audit(ctx: SessionCtx = Depends(current_session)):
    """Whether the sealed records after a run are intact: rules, signatures and stages, issues.

    A run's own record is checked by ``/api/runs/{run_id}/audit``.
    """

    pg_records = {
        "rules": rules_in_postgres(),
        "lifecycle": ledger_in_postgres(),
        "issues": issues_in_postgres(),
    }

    def check(record: Any, file: str, verify: Any) -> ChainCheck:
        path = data_path(file)
        in_file = not pg_records[record]
        if in_file and not path.is_file():  # looking must not create a store
            return ChainCheck(record=record, verified=None, events=0, note="nothing recorded yet")
        try:
            ok, events = verify(path)
        except STORE_ERRORS:
            return ChainCheck(record=record, verified=False, events=0, note="could not be read")
        return ChainCheck(
            record=record, verified=ok, events=events, note=None if ok else "has been altered"
        )

    def rules(path: Any) -> tuple[bool, int]:
        store = open_rule_store(path)
        rule_ids = {r.rule_id for r in store.list_by_status(*RuleStatus)}
        return store.verify_audit_chain()[0], sum(len(store.list_audit(r)) for r in rule_ids)

    def lifecycle(path: Any) -> tuple[bool, int]:
        ledger = open_ledger(path)
        try:
            if ledger_in_postgres():
                events = ledger.count(
                    "SELECT COUNT(*) FROM audit_events WHERE trace_id LIKE %s", ("rule:%",)
                )
            else:
                events = ledger.count("SELECT COUNT(*) FROM audit_events")
            return ledger.verify_chain(), events
        finally:
            ledger.close()

    def issues(path: Any) -> tuple[bool, int]:
        if issues_in_postgres():
            url = os.environ.get("DATABASE_URL", "")
            return verify_pg_issues_chain(url)[0], count_pg_issues_chain(url)
        chain = ChainedLog(path)
        return chain.verify()[0], sum(1 for _ in chain.iter_raw())

    records = [
        check("rules", "rules.sqlite3", rules),
        check("lifecycle", "lifecycle.db", lifecycle),
        check("issues", "issues_chain.jsonl", issues),
    ]
    known = [c.verified for c in records if c.verified is not None]
    return LifecycleAuditOut(verified=bool(known) and all(known), records=records)


# ------------------------------------------------------------------ mock bank


class DecideRequest(_Body):
    rule_id: str = Field(min_length=1, max_length=200)  # always named by the caller
    user_id: str | None = None  # one of the demonstration users
    customer_id: str | None = Field(default=None, max_length=100)
    application_id: str | None = Field(default=None, max_length=100)
    facility_amount: float = Field(gt=0, allow_inf_nan=False)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    borrower_class: str
    purpose: str
    sector: str
    existing_exposure: float = Field(default=0, ge=0, allow_inf_nan=False)
    exceptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _someone(self) -> DecideRequest:
        if not (self.user_id or self.customer_id):
            raise ValueError("user_id or customer_id is required")
        return self


class CurrentOut(BaseModel):
    user_id: str
    rule_id: str
    current: bank.BankDecision | None
    note: str | None = None


def _known_user(user_id: str) -> None:
    if user_id not in DEMO_USERS:
        raise _problem(404, "not_found", "This user does not exist.")


@router.post("/api/mockbank/decide", response_model=bank.BankDecision)
def bank_decide(
    body: DecideRequest,
    ctx: SessionCtx = Depends(require("analyst")),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    if body.user_id:
        _known_user(body.user_id)
    application = body.model_dump(exclude={"rule_id", "user_id"})
    application["application_id"] = body.application_id or f"APP-{uuid.uuid4().hex[:12]}"
    application["loan_amount"] = body.facility_amount
    with _errors():
        return bank.decide(
            store, ledger, body.rule_id, body.user_id or body.customer_id or "", application
        )


@router.get("/api/mockbank/user/{user_id}/current", response_model=CurrentOut)
def bank_current(
    user_id: str,
    rule_id: str,
    ctx: SessionCtx = Depends(current_session),
    store: RuleStore = Depends(get_store),
    ledger: Ledger = Depends(get_ledger),
):
    _known_user(user_id)
    with _errors():
        found = bank.current_for(store, ledger, rule_id, user_id)
    note = None if found else "This user has not made an application yet."
    return CurrentOut(user_id=user_id, rule_id=rule_id, current=found, note=note)
