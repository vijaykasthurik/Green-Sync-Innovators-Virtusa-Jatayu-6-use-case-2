# ruff: noqa: B008
"""FastAPI router for the Rulebook source and pending update decisions (Milestone C4)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import SessionCtx, current_session, require
from src.api.storage import data_path
from src.audit.c6 import AuditLog
from src.rulebook import (
    AlreadyDecidedError,
    DecisionIn,
    DraftCreationError,
    LocalRulebookSource,
    RulebookStore,
    fetch_updates,
)
from src.rulebook.store import MissingSourceQuoteError, StandaloneDraftStandIn

router = APIRouter(prefix="/api/rulebook", tags=["rulebook"])

_source: LocalRulebookSource | None = None
_store: RulebookStore | None = None
_audit: AuditLog | None = None
_draft_standin: StandaloneDraftStandIn | None = None
_on_change_callbacks: list[Callable[[dict[str, Any]], None]] = []


def register_change_listener(cb: Callable[[dict[str, Any]], None]) -> None:
    _on_change_callbacks.append(cb)


def _emit(event: dict[str, Any]) -> None:
    for cb in list(_on_change_callbacks):
        cb(event)


def get_rulebook_services() -> tuple[
    LocalRulebookSource,
    RulebookStore,
    StandaloneDraftStandIn,
    AuditLog,
]:
    global _source, _store, _audit, _draft_standin
    if _source is None:
        _source = LocalRulebookSource()
    if _audit is None:
        _audit = AuditLog(data_path("rulebook_audit.db"))
    if _store is None:
        _store = RulebookStore(data_path("rulebook.db"), audit_log=_audit)
        # Seed baseline entries once without creating spurious pending updates.
        fetch_updates(_source, _store, actor="system:seed")
    if _draft_standin is None:
        _draft_standin = StandaloneDraftStandIn()
    return _source, _store, _draft_standin, _audit


def reset_rulebook_services(
    *,
    source: LocalRulebookSource | None = None,
    store: RulebookStore | None = None,
    draft_creator: StandaloneDraftStandIn | None = None,
    audit: AuditLog | None = None,
) -> None:
    """Test hook for isolated Rulebook tests."""
    global _source, _store, _draft_standin, _audit
    _source = source
    _store = store
    _draft_standin = draft_creator
    _audit = audit


@router.get("/entries")
def list_entries(ctx: SessionCtx = Depends(current_session)):
    _, store, _, _ = get_rulebook_services()
    return {"items": [e.model_dump() for e in store.list_entries()]}


@router.get("/updates")
def list_updates(
    decision: str | None = Query(None, pattern="^(pending|approved|rejected)$"),
    ctx: SessionCtx = Depends(current_session),
):
    _, store, _, _ = get_rulebook_services()
    items = store.list_updates(decision=decision)
    return {"items": [u.model_dump() for u in items]}


@router.post("/fetch")
def trigger_fetch(ctx: SessionCtx = Depends(require("admin"))):
    source, store, _, _ = get_rulebook_services()
    detected = fetch_updates(source, store, actor=ctx.user.email)
    if detected:
        _emit({"type": "rulebook.fetched", "count": len(detected)})
    return {"detected": [u.model_dump() for u in detected], "count": len(detected)}


@router.patch("/updates/{update_id}/decision")
def decide_update(
    update_id: str,
    body: DecisionIn,
    ctx: SessionCtx = Depends(require("admin")),
):
    _, store, draft_standin, _ = get_rulebook_services()
    actor = body.actor.strip() if body.actor and body.actor.strip() else ctx.user.email
    try:
        updated, draft = store.decide_update(
            update_id=update_id,
            decision=body.decision,
            reason=body.reason,
            actor=actor,
            draft_creator=draft_standin if body.decision == "approved" else None,
        )
    except KeyError:
        raise HTTPException(
            404,
            detail={"code": "not_found", "message": f"Rulebook update {update_id} not found."},
        ) from None
    except AlreadyDecidedError as exc:
        raise HTTPException(
            409,
            detail={"code": "already_decided", "message": str(exc)},
        ) from exc
    except MissingSourceQuoteError as exc:
        raise HTTPException(
            422,
            detail={"code": "missing_source_quote", "message": str(exc)},
        ) from exc
    except (DraftCreationError, ValueError) as exc:
        raise HTTPException(
            422,
            detail={"code": "draft_creation_failed", "message": str(exc)},
        ) from exc

    _emit(
        {
            "type": f"rulebook.update.{body.decision}",
            "update_id": update_id,
            "draft_version": draft.version if draft else None,
        }
    )
    return {
        "update": updated.model_dump(),
        "draft": draft.model_dump() if draft else None,
        "draft_backend": "stand_in_pending_rule_core_merge" if draft else None,
    }
