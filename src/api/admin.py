# ruff: noqa: B008
"""Admin dashboard aggregator and live SSE stream (Milestone C5).

Aggregates owning packages' interfaces; never reimplements them.
If a section cannot be read, returns ``{"value": None, "reason": "..."}``,
NEVER a misleading empty list/object.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from src.api import rulebook as rulebook_api
from src.api.auth import SessionCtx, current_session, require
from src.db.stores import get_stores
from src.gate2.service import get_gate2_summary
from src.issues.store import list_open_issues_summary
from src.rollout.monitors import get_monitors_summary
from src.rollout.service import get_active_rollout_summary
from src.rollout.summary import stage_ladder

router = APIRouter(prefix="/api/admin", tags=["admin"])

_EVENT_LOG: deque[dict[str, Any]] = deque(maxlen=200)
_EVENT_SEQ = 0


def publish_admin_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Append an event to the admin live stream ring buffer."""
    global _EVENT_SEQ
    _EVENT_SEQ += 1
    ev = {"seq": _EVENT_SEQ, "ts": time.time(), **payload}
    _EVENT_LOG.append(ev)
    return ev


# Subscribe to Rulebook state changes so the admin UI updates live.
rulebook_api.register_change_listener(publish_admin_event)


def _section_pending_updates() -> dict[str, Any]:
    try:
        _, store, _, _ = rulebook_api.get_rulebook_services()
        items = [u.model_dump() for u in store.list_updates(decision="pending")]
        return {"value": items, "reason": None}
    except Exception as exc:
        return {"value": None, "reason": f"rulebook unavailable: {exc}"}


def _section_comparison() -> dict[str, Any]:
    from src.api.comparison import latest_comparison

    try:
        return latest_comparison()
    except Exception as exc:
        return {"value": None, "reason": f"the comparison could not be read: {exc}"}


def _section(read: Callable[[], Any]) -> dict[str, Any]:
    """One section, or null with the reason its owner gave. The text is shown to people."""
    try:
        return {"value": read(), "reason": None}
    except Exception as exc:
        return {"value": None, "reason": str(exc) or "the reason was not reported"}


@router.get("/users")
def list_accounts(ctx: SessionCtx = Depends(require("admin"))):
    """Every account that can sign in. The password hash never leaves the server."""
    users = [
        {
            "id": u["id"],
            "email": u["email"],
            "name": u.get("name") or u["email"],
            "role": u.get("role") or "analyst",
            # No account can be switched off yet: one can sign in when it has a password.
            "active": bool(u.get("password_hash")),
        }
        for u in get_stores().auth.list_users()
    ]
    return {"users": sorted(users, key=lambda u: u["email"].lower())}


@router.get("/dashboard")
def admin_dashboard(ctx: SessionCtx = Depends(current_session)):
    """Return every section of the Admin dashboard in one call."""
    return {
        "pending_updates": _section_pending_updates(),
        "rulebook_source": rulebook_api.source_status(),
        "comparison": _section_comparison(),
        "stages": _section(stage_ladder),
        "rollout": _section(get_active_rollout_summary),
        "open_issues": _section(list_open_issues_summary),
        "gate2": _section(get_gate2_summary),
        "monitors": _section(get_monitors_summary),
    }


@router.get("/events")
async def admin_events(
    request: Request,
    ctx: SessionCtx = Depends(current_session),
):
    """SSE stream reusing the FastAPI StreamingResponse pattern in src/api/app.py."""
    last_header = request.headers.get("last-event-id")
    try:
        sent = int(last_header) if last_header else 0
    except ValueError:
        sent = 0

    async def gen():
        nonlocal sent
        last_ping = time.time()
        yield ": connected\n\n"
        while True:
            if await request.is_disconnected():
                return
            fresh = [ev for ev in list(_EVENT_LOG) if ev["seq"] > sent]
            for ev in fresh:
                sent = ev["seq"]
                yield (
                    f"id: {ev['seq']}\nevent: admin\n"
                    f"data: {json.dumps(ev, separators=(',', ':'))}\n\n"
                )
            if not fresh:
                if time.time() - last_ping > 15:
                    last_ping = time.time()
                    yield ": ping\n\n"
                await asyncio.sleep(0.4)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
