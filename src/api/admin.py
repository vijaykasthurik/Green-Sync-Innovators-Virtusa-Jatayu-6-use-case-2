# ruff: noqa: B008
"""Admin dashboard aggregator and live SSE stream (Milestone C5).

Aggregates owning packages' interfaces; never reimplements them.
If a section's owning backend is not yet available on main, returns
``{"value": None, "reason": "..."}`` — NEVER a misleading empty list/object.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from src.api import rulebook as rulebook_api
from src.api.auth import SessionCtx, current_session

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


def _unavailable(owner: str, pkg: str) -> dict[str, Any]:
    return {
        "value": None,
        "reason": f"not available — {pkg} ({owner}) is not yet merged onto main",
    }


def _try_section(module_name: str, getter_name: str, owner: str, pkg: str) -> dict[str, Any]:
    """Read through owning package if installed on main; else return null with reason."""
    try:
        mod = __import__(module_name, fromlist=[getter_name])
        fn = getattr(mod, getter_name, None)
        if fn is None:
            return _unavailable(owner, pkg)
        return {"value": fn(), "reason": None}
    except ImportError:
        return _unavailable(owner, pkg)
    except Exception as exc:
        return {"value": None, "reason": f"{pkg} unavailable: {exc}"}


@router.get("/dashboard")
def admin_dashboard(ctx: SessionCtx = Depends(current_session)):
    """Return every section of the Admin dashboard in one call."""
    return {
        "pending_updates": _section_pending_updates(),
        "rulebook_source": rulebook_api.source_status(),
        "comparison": _section_comparison(),
        "stages": _try_section(
            "src.rollout.summary",
            "stage_ladder",
            "Sudharsan E",
            "src/rollout/",
        ),
        "rollout": _try_section(
            "src.rollout.service",
            "get_active_rollout_summary",
            "Sudharsan E",
            "src/rollout/",
        ),
        "open_issues": _try_section(
            "src.issues.store",
            "list_open_issues_summary",
            "Denipal",
            "src/issues/",
        ),
        "gate2": _try_section(
            "src.gate2.service",
            "get_gate2_summary",
            "Sudharsan E",
            "src/gate2/",
        ),
        "monitors": _try_section(
            "src.rollout.monitors",
            "get_monitors_summary",
            "Sudharsan E",
            "src/rollout/",
        ),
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
