# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""Four rule lifecycle REST endpoints (Milestone 2).

GET    /api/rules/{rule_id}
GET    /api/rules/{rule_id}/versions
POST   /api/rules/{rule_id}/versions            (always creates a DRAFT; 422 otherwise)
PATCH  /api/rules/{rule_id}/versions/{n}/status (only way status or share changes)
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
from src.gate2.signatures import gate2_state
from src.rollout.ledger import Ledger
from src.shadow.service import shadow_result
from src.store.rules import GateBlocked, IllegalTransition, NotAuthorised, RuleStore

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _store() -> RuleStore:
    return RuleStore(data_path("rules.sqlite3"))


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
    allow_supersede: bool = False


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
    ledger = Ledger(data_path("lifecycle.db"))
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

        if (current.status, new_status) == (RuleStatus.SHADOW, RuleStatus.LIVE):
            g2 = gate2_state(ledger, rule_id, version)
            sh = shadow_result(store, ledger, rule_id, version)
            return {
                "gate2": g2.status == "passed",
                "shadow_coverage": sh.coverage_met,
                "no_unexplained_disagreement": sh.unexplained == 0,
            }
        return {}
    finally:
        ledger.close()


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
    server_gates = _compute_server_gates(store, rule_id, version, body.status)
    try:
        if (
            current is not None
            and current.status == RuleStatus.SHADOW
            and body.status == RuleStatus.LIVE
            and store.get_live(rule_id) is not None
        ):
            updated = store.promote_candidate(
                rule_id,
                version,
                share=body.share if body.share is not None else 100,
                actor=ctx.user.id,
                actor_role=ctx.user.role,
                gates_passed=server_gates,
                gates_source="server",
                reason=body.reason,
            )
        else:
            updated = store.set_status(
                rule_id,
                version,
                body.status,
                actor=ctx.user.id,
                actor_role=ctx.user.role,
                share=body.share,
                gates_passed=server_gates,
                gates_source="server",
                reason=body.reason,
                allow_supersede=body.allow_supersede,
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
