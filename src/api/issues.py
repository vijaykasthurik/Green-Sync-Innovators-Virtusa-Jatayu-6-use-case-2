# ruff: noqa: B008  (FastAPI Query defaults)
"""FastAPI router for issue reporting and admin actions (/api/issues).

Nothing here triggers a rollback automatically. When an admin explicitly chooses
``action='roll_back'``, this router calls the configured rollback endpoint hook
(Sudharsan's package) instead of mutating rule state itself.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import SessionCtx, current_session, require
from src.api.config import get_settings
from src.audit.c6 import AuditLog
from src.issues.models import Issue, IssueActionIn, IssueCreate, IssueQueueOut, IssueStatus
from src.issues.store import IssueStore

router = APIRouter(prefix="/api/issues", tags=["issues"])

# Signature: (rule_id, reason, actor, issue_id) -> dict[str, Any]
RollbackCaller = Callable[[str, str, str, str], dict[str, Any]]
_rollback_caller: RollbackCaller | None = None
_store_override: IssueStore | None = None


def set_rollback_caller(caller: RollbackCaller | None) -> None:
    """Inject Sudharsan's rollback endpoint caller (used by integration and tests)."""
    global _rollback_caller
    _rollback_caller = caller


def set_issue_store(store: IssueStore | None) -> None:
    """Inject a custom IssueStore (used by tests)."""
    global _store_override
    _store_override = store


def _get_store() -> tuple[IssueStore, bool]:
    if _store_override is not None:
        return _store_override, False
    data_dir = get_settings().data_dir
    audit = AuditLog(db_path=data_dir / "issues_audit.db")
    store = IssueStore(
        db_path=data_dir / "issues.db",
        log_path=data_dir / "issues_chain.jsonl",
        audit_log=audit,
        trace_id="issues",
    )
    return store, True


@router.post("", response_model=Issue, status_code=201)
def create_issue(
    body: IssueCreate,
    ctx: SessionCtx = Depends(require("analyst")),
) -> Issue:
    """Report a new issue tied to rule_id, rule_version, and stage."""
    store, owned = _get_store()
    try:
        return store.report(body)
    finally:
        if owned:
            store.close()


@router.get("", response_model=IssueQueueOut)
def list_issues(
    status: IssueStatus | None = Query(None, description="Optional status filter"),
    ctx: SessionCtx = Depends(current_session),
) -> IssueQueueOut:
    """Return the admin issue queue, pinning open critical issues and reporting ``armed``."""
    store, owned = _get_store()
    try:
        items = store.list(status=status)
        open_critical = sum(1 for i in items if i.severity == "critical" and i.status == "open")
        if status not in (None, "open"):
            # armed reflects whether any open critical issue exists globally in the store
            open_critical = sum(
                1
                for i in store.list(status="open")
                if i.severity == "critical" and i.status == "open"
            )
        return IssueQueueOut(
            issues=items,
            armed=open_critical > 0,
            open_critical_count=open_critical,
        )
    finally:
        if owned:
            store.close()


@router.get("/{issue_id}", response_model=Issue)
def get_issue(
    issue_id: str,
    ctx: SessionCtx = Depends(current_session),
) -> Issue:
    """Fetch a single issue by id."""
    store, owned = _get_store()
    try:
        issue = store.get(issue_id)
        if issue is None:
            raise HTTPException(
                404,
                detail={"code": "not_found", "message": f"Issue {issue_id!r} not found."},
            )
        return issue
    finally:
        if owned:
            store.close()


@router.patch("/{issue_id}/action", response_model=Issue)
def action_issue(
    issue_id: str,
    body: IssueActionIn,
    ctx: SessionCtx = Depends(require("admin")),
) -> Issue:
    """Admin action on an issue: acknowledge, hold, or roll_back.

    ``roll_back`` delegates to Sudharsan's rollback endpoint hook and never
    mutates rule state inside this package.
    """
    store, owned = _get_store()
    try:
        existing = store.get(issue_id)
        if existing is None:
            raise HTTPException(
                404,
                detail={"code": "not_found", "message": f"Issue {issue_id!r} not found."},
            )
        actor = ctx.user.id  # an email can change; the audit must not
        if body.action == "roll_back":
            if _rollback_caller is None:
                raise HTTPException(
                    503,
                    detail={
                        "code": "rollback_unavailable",
                        "message": "Rollback endpoint is not available.",
                    },
                )
            _rollback_caller(existing.rule_id, body.reason, actor, existing.issue_id)
        return store.record_action(
            issue_id,
            action=body.action,
            reason=body.reason,
            actor=actor,
        )
    finally:
        if owned:
            store.close()
