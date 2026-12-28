# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""Rule lifecycle REST endpoints (Milestone 2).

GET    /api/rules                                (every rule with its live version)
GET    /api/rules/{rule_id}
GET    /api/rules/{rule_id}/versions
POST   /api/rules/{rule_id}/versions            (always creates a DRAFT; 422 otherwise)
PATCH  /api/rules/{rule_id}/versions/{n}/status (status changes, except promotion to live)

Shadow -> live, and every later change of share, belongs to PATCH /api/rollout/{rule_id}/stage
(docs/adr/0002-promotion-only-through-rollout.md).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from src.api.auth import SessionCtx, current_session, require
from src.api.storage import data_path
from src.backtest.service import latest_scoring
from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rollout.pg_ledger import open_ledger
from src.store.open_rules import open_rule_store
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _store() -> RuleStore:
    return open_rule_store(data_path("rules.sqlite3"))


class CreateDraftRequest(BaseModel):
    """Schema-level refusal: POST can ONLY create a draft with share=None."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    status: Literal["draft"] = "draft"
    share: None = None
    description: str = ""
    dsl: str
    action: str | None = None
    subject: str | None = None
    document_id: str | None = None
    keywords: list[str] = Field(default_factory=list)
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    linked_policy_clause: str | None = None
    effective_date: date | None = None
    last_changed: date | None = None
    parent_version: int | None = None
    change_intent: str | None = None
    obligation: str | None = None
    source_circular: str | None = None
    source_quote: str | None = None


class StatusPatchRequest(BaseModel):
    """Status transition request. Gate results are ALWAYS computed server-side."""

    model_config = ConfigDict(extra="forbid")

    status: RuleStatus
    share: int | None = Field(default=None, ge=0, le=100)
    reason: str = ""
    withdraw_rule: bool = False  # required to retire the live version: no version stays live


def _compute_server_gates(
    store: RuleStore,
    rule_id: str,
    version: int,
    new_status: RuleStatus,
) -> dict[str, bool]:
    """Compute gate outcomes strictly from server-side Ledger evidence."""
    current = store.get_version(rule_id, version)
    if current is None:
        return {}
    ledger = open_ledger(data_path("lifecycle.db"))
    try:
        if (current.status, new_status) == (RuleStatus.DRAFT, RuleStatus.SHADOW):
            scoring = latest_scoring(ledger, rule_id, version)
            if scoring is None:
                return {
                    "validators": False,
                    "backtest": False,
                    "selftest": False,
                    "impact": False,
                }
            live = store.get_live(rule_id)
            gates = {g: why is None for g, why in scoring.gates().items()}
            if live is None or live.version != scoring.compared_with:
                gates["backtest"] = False
            return gates
        return {}
    finally:
        ledger.close()


class RuleListItem(BaseModel):
    rule_id: str
    subject: str | None = None
    live_version: int | None = None  # None: no version of this rule is live
    live_share: int | None = None
    latest_version: int
    latest_status: str


class RuleListOut(BaseModel):
    items: list[RuleListItem]


@router.get("", response_model=RuleListOut)
def list_rules(ctx: SessionCtx = Depends(current_session)) -> RuleListOut:
    """Every rule in the store. Read only, so a screen never has to name a rule itself."""
    by_rule: dict[str, list[RuleVersion]] = {}
    for rule in _store().list_by_status(*RuleStatus):
        by_rule.setdefault(rule.rule_id, []).append(rule)
    items = []
    for rule_id, versions in sorted(by_rule.items()):
        live = next((v for v in versions if v.status == RuleStatus.LIVE), None)
        latest = max(versions, key=lambda v: v.version)
        shown = live or latest
        items.append(
            RuleListItem(
                rule_id=rule_id,
                subject=shown.subject or shown.description or None,
                live_version=live.version if live else None,
                live_share=live.share if live else None,
                latest_version=latest.version,
                latest_status=latest.status.value,
            )
        )
    return RuleListOut(items=items)


@router.get("/{rule_id}")
def get_live_rule(rule_id: str, ctx: SessionCtx = Depends(current_session)) -> dict[str, Any]:
    rule = _store().get_live(rule_id)
    if rule is None:
        raise HTTPException(
            404,
            detail={
                "code": "not_found",
                "message": f"No live version found for rule '{rule_id}'.",
            },
        )
    return rule.model_dump(mode="json")


@router.get("/{rule_id}/versions")
def list_rule_versions(
    rule_id: str, ctx: SessionCtx = Depends(current_session)
) -> list[dict[str, Any]]:
    versions = _store().list_versions(rule_id)
    if not versions:
        raise HTTPException(
            404,
            detail={
                "code": "not_found",
                "message": f"No versions found for rule '{rule_id}'.",
            },
        )
    return [v.model_dump(mode="json") for v in versions]


@router.post("/{rule_id}/versions", status_code=201)
def create_rule_draft(
    rule_id: str,
    body: CreateDraftRequest,
    ctx: SessionCtx = Depends(require("analyst")),
) -> dict[str, Any]:
    rule = RuleVersion(
        rule_id=rule_id,
        version=body.version,
        status=RuleStatus.DRAFT,
        description=body.description,
        dsl=body.dsl,
        action=body.action,
        subject=body.subject,
        document_id=body.document_id,
        keywords=body.keywords,
        threshold=body.threshold,
        exceptions=body.exceptions,
        linked_policy_clause=body.linked_policy_clause,
        effective_date=body.effective_date,
        last_changed=body.last_changed,
        parent_version=body.parent_version,
        share=None,
        change_intent=body.change_intent,
        obligation=body.obligation,
        source_circular=body.source_circular,
        source_quote=body.source_quote,
        created_at=datetime.now(UTC).isoformat(),
        created_by=ctx.user.id,
    )
    try:
        saved = _store().create_draft(rule, actor=ctx.user.id, role=ctx.user.role)
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc) or "PRIMARY KEY" in str(exc):
            raise HTTPException(
                409,
                detail={
                    "code": "version_exists",
                    "message": f"Version {body.version} already exists for rule '{rule_id}'.",
                },
            ) from exc
        raise
    return saved.model_dump(mode="json")


@router.patch("/{rule_id}/versions/{version}/status")
def patch_rule_status(
    rule_id: str,
    version: int,
    body: StatusPatchRequest,
    ctx: SessionCtx = Depends(current_session),
) -> dict[str, Any]:
    store = _store()
    current = store.get_version(rule_id, version)
    if (
        current is not None
        and current.status == RuleStatus.SHADOW
        and body.status == RuleStatus.LIVE
    ):
        # One way to live. The rollout route checks open critical issues, stage order and
        # time per stage; a second route would have to copy those checks and would drift.
        raise HTTPException(
            409,
            detail={
                "code": "use_rollout",
                "message": "A shadow version goes live only through the staged rollout: "
                f"PATCH /api/rollout/{rule_id}/stage.",
            },
        )
    server_gates = _compute_server_gates(store, rule_id, version, body.status)
    # Naming no share keeps the version's own. It never means "everyone".
    share = body.share if body.share is not None else getattr(current, "share", None)
    try:
        updated = store.set_status(
            rule_id,
            version,
            body.status,
            actor=ctx.user.id,
            actor_role=ctx.user.role,
            share=share,
            gates_passed=server_gates,
            gates_source="server",
            reason=body.reason,
            withdraw_rule=body.withdraw_rule,
        )
    except KeyError as exc:
        raise HTTPException(
            404,
            detail={
                "code": "not_found",
                "message": f"Version {version} not found for rule '{rule_id}'.",
            },
        ) from exc
    except NotAuthorised as exc:
        raise HTTPException(
            403,
            detail={"code": "not_authorised", "message": str(exc)},
        ) from exc
    except GateBlocked as exc:
        raise HTTPException(
            409,
            detail={"code": "gate_blocked", "gate": exc.gate, "message": str(exc)},
        ) from exc
    except IllegalTransition as exc:
        raise HTTPException(
            409,
            detail={"code": "illegal_transition", "message": str(exc)},
        ) from exc
    return updated.model_dump(mode="json")
