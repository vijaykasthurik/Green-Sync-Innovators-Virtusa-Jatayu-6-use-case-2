# ruff: noqa: B008
"""FastAPI router for the Rulebook source and pending update decisions (Milestone C4).

Integrated with Akash S M's append-only ``src.store.rules.RuleStore``:
approving a Rulebook update creates a real **DRAFT** ``RuleVersion``
(``status='draft'``, ``share=None``) carrying ``source_circular`` and
``source_quote``. Approval NEVER creates a live rule.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import SessionCtx, current_session, require
from src.api.storage import data_path
from src.audit.c6 import AuditLog
from src.audit.pg_audit import open_audit_log
from src.contracts.obligation import ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rulebook import (
    AlreadyDecidedError,
    DecisionIn,
    DraftCreationError,
    DraftCreator,
    DraftVersionResult,
    LocalRulebookSource,
    RulebookEntry,
    RulebookStore,
    fetch_updates,
)
from src.rulebook.pg_store import open_rulebook_store
from src.rulebook.store import MissingSourceQuoteError
from src.store.open_rules import open_rule_store
from src.store.rules import RuleStore

router = APIRouter(prefix="/api/rulebook", tags=["rulebook"])

# Said by the API and shown as it is. A button that can never find anything must not exist.
NOT_CONNECTED = "No rulebook source is connected, so updates cannot be fetched."

_VALID_COMPARATORS = {"<", "<=", ">", ">=", "==", "!=", "max", "min", "exact"}

_source: LocalRulebookSource | None = None
_store: RulebookStore | None = None
_audit: AuditLog | None = None
_draft_creator: DraftCreator | None = None
_on_change_callbacks: list[Callable[[dict[str, Any]], None]] = []


class RuleStoreDraftCreator:
    """Adapter calling Akash S M's real ``RuleStore.create_draft``."""

    def __init__(self, rule_store: RuleStore | None = None) -> None:
        self._explicit_store = rule_store

    def _get_store(self) -> RuleStore:
        return (
            self._explicit_store
            if self._explicit_store is not None
            else open_rule_store(data_path("rules.sqlite3"))
        )

    def create_draft(
        self,
        *,
        entry: RulebookEntry,
        actor: str,
        reason: str,
    ) -> DraftVersionResult:
        if not entry.source_quote or not entry.source_quote.strip():
            raise MissingSourceQuoteError("Draft requires a verbatim source_quote.")

        rule_store = self._get_store()
        existing = rule_store.list_versions(entry.rule_id)
        next_version = max((v.version for v in existing), default=0) + 1
        live = rule_store.get_live(entry.rule_id)
        parent_version = (
            live.version
            if live is not None
            else (existing[-1].version if existing else None)
        )

        comp = entry.condition_op if entry.condition_op in _VALID_COMPARATORS else "=="
        threshold = ThresholdSpec(
            value=entry.threshold_value,
            unit=entry.threshold_unit,
            comparator=comp,  # type: ignore[arg-type]
        )
        try:
            eff_date: date | None = date.fromisoformat(entry.effective_from)
        except ValueError:
            eff_date = None

        dsl = (
            f"IF {entry.condition_field} {entry.condition_op} {entry.threshold_value:g} "
            f"THEN {entry.action}"
        )
        rule = RuleVersion(
            rule_id=entry.rule_id,
            version=next_version,
            status=RuleStatus.DRAFT,
            description=f"Draft from Rulebook {entry.entry_id} (rev {entry.revision}): {reason}",
            dsl=dsl,
            action=entry.action,
            subject=entry.subject,
            document_id=entry.source_ref,
            keywords=[],
            threshold=threshold,
            exceptions=[],
            linked_policy_clause=None,
            effective_date=eff_date,
            last_changed=None,
            parent_version=parent_version,
            share=None,
            change_intent=f"rulebook:{entry.entry_id}:rev{entry.revision}",
            obligation=None,
            source_circular=entry.source_ref,
            source_quote=entry.source_quote,
            created_at=datetime.now(UTC).isoformat(),
            created_by=actor,
        )
        try:
            saved = rule_store.create_draft(rule, actor=actor, role="admin")
        except Exception as exc:
            raise DraftCreationError(f"RuleStore refused draft creation: {exc}") from exc

        return DraftVersionResult(
            rule_id=saved.rule_id,
            version=saved.version,
            status="draft",
            source_ref=saved.source_circular or entry.source_ref,
            source_quote=saved.source_quote or entry.source_quote,
        )


def register_change_listener(cb: Callable[[dict[str, Any]], None]) -> None:
    _on_change_callbacks.append(cb)


def _emit(event: dict[str, Any]) -> None:
    for cb in list(_on_change_callbacks):
        cb(event)


def source_status() -> dict[str, Any]:
    """Whether there is a source to fetch from, in the shape of a dashboard section."""
    source, _, _, _ = get_rulebook_services()
    if source is None:
        return {"value": None, "reason": NOT_CONNECTED}
    return {"value": {"connected": True}, "reason": None}


def get_rulebook_services() -> tuple[
    LocalRulebookSource | None,
    RulebookStore,
    DraftCreator,
    AuditLog,
]:
    global _store, _audit, _draft_creator
    if _audit is None:
        _audit = open_audit_log(data_path("rulebook_audit.db"), trace_id="rulebook")
    if _store is None:
        _store = open_rulebook_store(data_path("rulebook.db"), audit_log=_audit)
    if _draft_creator is None:
        _draft_creator = RuleStoreDraftCreator()
    return _source, _store, _draft_creator, _audit


def reset_rulebook_services(
    *,
    source: LocalRulebookSource | None = None,
    store: RulebookStore | None = None,
    draft_creator: DraftCreator | None = None,
    audit: AuditLog | None = None,
) -> None:
    """Test hook for isolated Rulebook tests."""
    global _source, _store, _draft_creator, _audit
    _source = source
    _store = store
    _draft_creator = draft_creator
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
    if source is None:
        raise HTTPException(409, detail={"code": "not_connected", "message": NOT_CONNECTED})
    detected = fetch_updates(source, store, actor=ctx.user.id)
    if detected:
        _emit({"type": "rulebook.fetched", "count": len(detected)})
    return {"detected": [u.model_dump() for u in detected], "count": len(detected)}


@router.patch("/updates/{update_id}/decision")
def decide_update(
    update_id: str,
    body: DecisionIn,
    ctx: SessionCtx = Depends(require("admin")),
):
    _, store, draft_creator, _ = get_rulebook_services()
    try:
        updated, draft = store.decide_update(
            update_id=update_id,
            decision=body.decision,
            reason=body.reason,
            actor=ctx.user.id,
            draft_creator=draft_creator if body.decision == "approved" else None,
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

    backend_name = (
        "rule_store"
        if isinstance(draft_creator, RuleStoreDraftCreator)
        else "custom_draft_creator"
    )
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
        "draft_backend": backend_name if draft else None,
    }
