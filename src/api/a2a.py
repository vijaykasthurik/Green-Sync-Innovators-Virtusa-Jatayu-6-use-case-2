# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""A2A (Agent2Agent) facade: public Agent Card + authenticated JSON-RPC 2.0 endpoint.

Single-agent facade over the existing compliance pipeline. Adds no new pipeline
capability: delegates strictly to ``uploads``, ``reference``, ``jobs``, and
``readmodels``. All public strings pass through ``sanitize.clean_obj``.

Auth choice: option (a) — reuses ``current_session`` (HttpOnly session cookie +
``x-csrf-token`` header on POST) and enforces ``analyst`` role via ``User.can``
on mutating methods (``message/send`` new runs and ``tasks/cancel``).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from src.api import auth, jobs, readmodels, reference, uploads
from src.api.auth import LIMITER, SessionCtx, current_session
from src.api.config import get_settings
from src.api.sanitize import clean_obj
from src.api.storage import RunPaths

log = logging.getLogger("api.a2a")
router = APIRouter(tags=["a2a"])

PROTOCOL_VERSION = "1.0"
AGENT_VERSION = "1.0.0"

_STATE_MAP: dict[str, str] = {
    "queued": "submitted",
    "starting": "working",
    "running": "working",
    "succeeded": "completed",
    "cancelled": "canceled",
    "failed": "failed",
}

_SKILLS: list[dict[str, Any]] = [
    {
        "id": "document_ingest_ocr",
        "name": "Document Ingest & Routing",
        "description": (
            "Reads a regulatory circular PDF. A deterministic router classifies every "
            "page as text-only, hybrid, OCR-needed or empty, and optical text extraction "
            "runs only on pages that need it. Returns clauses with page and "
            "character-offset provenance."
        ),
        "tags": ["ingestion", "routing", "clauses", "provenance"],
        "inputModes": ["application/pdf"],
        "outputModes": ["application/json"],
    },
    {
        "id": "obligation_extraction",
        "name": "Obligation Extraction",
        "description": (
            "Extracts structured obligations from segmented clauses, each carrying "
            "the exact verbatim sentence it came from."
        ),
        "tags": ["extraction", "obligations", "quotes"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "blind_verification_and_grounding",
        "name": "Blind Verification & Grounding",
        "description": (
            "A second extractor independently re-reads the same clauses without seeing "
            "the first extractor's output. Deterministic code then verifies every quote "
            "exists character-for-character in the source text and re-reads every number, "
            "date, percentage and threshold."
        ),
        "tags": ["verification", "grounding", "maker-checker"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "adversarial_debate",
        "name": "Adversarial Debate",
        "description": (
            "Where the two extractors disagree, one agent argues the obligation applies, "
            "a second argues it does not, and a third weighs both and recommends a ruling. "
            "It never auto-approves."
        ),
        "tags": ["debate", "applicability", "adjudication"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "policy_and_rule_comparison",
        "name": "Policy & Rule Comparison",
        "description": (
            "Compares three objects: the circular, the bank's written policy, and the live "
            "rule the bank's systems run — including policy against live rule to detect "
            "silent drift. When the bank policy is unavailable, the comparison reports "
            "itself as not-compared with a plain reason from the run snapshot "
            "(policy_included and policy_reason) rather than being skipped silently."
        ),
        "tags": ["comparison", "drift", "policy", "rules"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "gap_analysis_and_change_intents",
        "name": "Gap Analysis & Change Intents",
        "description": (
            "Explains what the policy or the live rule does not cover and drafts a "
            "structured Change Intent for a human to review. Change Intents are never "
            "executable."
        ),
        "tags": ["gaps", "change-intents", "human-review"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "audit_chain_verification",
        "name": "Audit Chain Verification",
        "description": (
            "Verifies the append-only SHA-256 hash-chained audit log for a run and "
            "reports whether the chain is intact."
        ),
        "tags": ["audit", "integrity", "hash-chain"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
    {
        "id": "page_inspection",
        "name": "Page Inspection",
        "description": (
            "Returns per-page diagnostics: native text versus optical extraction regions, "
            "clause boundaries, fragment confidence and source."
        ),
        "tags": ["diagnostics", "pages", "provenance"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json"],
    },
]


def _user_names() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        data = json.loads(get_settings().resolved_users_file.read_text(encoding="utf-8"))
        for u in data.get("users", []):
            out[u["id"]] = u.get("name") or u["email"]
    except (OSError, json.JSONDecodeError, KeyError):
        pass
    return out


def _record_action(
    user: auth.User, action: str, detail: str = "", run_id: str | None = None
) -> None:
    """Append to the same hash-chained actions log as ``app._action`` with identical shape."""
    readmodels.actions_log().append(
        {
            "ts": jobs.now_iso(),
            "user_id": user.id,
            "user_name": user.name,
            "action": action,
            "detail": detail[:500],
            "run_id": run_id,
        }
    )
    log.info(
        "user action",
        extra={"user_id": user.id, "run_id": run_id, "action": action},
    )


def _find_duplicate(sha256: str) -> dict[str, Any] | None:
    for j in jobs.list_jobs():
        if j.get("sha256") == sha256:
            return j
    return None


def _require_analyst(ctx: SessionCtx, req_id: Any) -> JSONResponse | None:
    try:
        allowed = ctx.user.can("analyst")
    except KeyError:
        allowed = False
    if not allowed:
        return _rpc_error(
            req_id, -32003, "Your role does not allow this.", http_status=403
        )
    return None


def _build_agent_card(request: Request) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    card: dict[str, Any] = {
        "name": "Circular Compliance Orchestrator",
        "description": (
            "Single-agent facade over a regulatory circular compliance pipeline: "
            "routes and reads circular PDFs, extracts and independently verifies "
            "obligations with verbatim quote grounding, runs adversarial applicability "
            "debate, performs three-way circular/policy/rule comparison (explicitly "
            "reporting not-compared with a reason when the policy is unavailable), "
            "drafts non-executable Change Intents for human review, exposes per-page "
            "diagnostics, and verifies the SHA-256 hash-chained audit log."
        ),
        "version": AGENT_VERSION,
        "supportedInterfaces": [
            {
                "url": f"{base}/a2a",
                "protocolBinding": "JSONRPC",
                "protocolVersion": PROTOCOL_VERSION,
            }
        ],
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "securitySchemes": {
            "sessionCookie": {
                "type": "apiKey",
                "in": "cookie",
                "name": auth.SESSION_COOKIE,
                "description": (
                    "Authenticated session cookie issued by /api/auth/login, paired "
                    "with the x-csrf-token header on POST /a2a requests."
                ),
            }
        },
        "security": [{"sessionCookie": []}],
        "defaultInputModes": ["application/pdf", "application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": _SKILLS,
    }
    return clean_obj(card)


def _rpc_error(
    req_id: Any,
    code: int,
    message: str,
    http_status: int = 200,
    data: Any = None,
) -> JSONResponse:
    err: dict[str, Any] = {"code": code, "message": clean_obj(message)}
    if data is not None:
        err["data"] = clean_obj(data)
    return JSONResponse(
        status_code=http_status,
        content={"jsonrpc": "2.0", "id": req_id, "error": err},
    )


def _rpc_ok(req_id: Any, result: Any) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"jsonrpc": "2.0", "id": req_id, "result": clean_obj(result)},
    )


def _to_jsonable(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, list):
        return [_to_jsonable(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _to_jsonable(v) for k, v in obj.items()}
    return obj


def _task_payload(
    job: dict[str, Any], user: auth.User, skill: str | None = None
) -> tuple[dict[str, Any] | None, str | None]:
    raw_status = job.get("status", "")
    state = _STATE_MAP.get(raw_status)
    if state is None:
        return None, f"Unknown task status: {raw_status!r}"

    run_id = job["run_id"]
    events = jobs.read_events(run_id, after=0)
    history = [
        {
            "seq": ev.get("seq"),
            "timestamp": ev.get("ts"),
            "stage": ev.get("stage"),
            "kind": ev.get("kind"),
            "status": ev.get("status"),
            "message": ev.get("message"),
        }
        for ev in events
    ]

    artifacts: list[dict[str, Any]] = []
    if raw_status == "succeeded":
        if skill == "audit_chain_verification":
            data = readmodels.audit(run_id)
        elif skill == "policy_and_rule_comparison":
            data = readmodels.comparisons(run_id, job)
        elif skill == "gap_analysis_and_change_intents":
            data = readmodels.changes(run_id, job, user)
        elif skill == "obligation_extraction":
            data = readmodels.requirements(run_id)
        else:
            data = readmodels.run_summary(job, user, _user_names())
        artifacts.append(
            {
                "artifactId": f"{run_id}:{skill or 'summary'}",
                "name": skill or "run_summary",
                "parts": [{"kind": "data", "data": _to_jsonable(data)}],
            }
        )

    return {
        "id": run_id,
        "status": {
            "state": state,
            "timestamp": job.get("finished_at") or job.get("started_at") or job.get("created_at"),
            "message": (
                job["error"].get("message") if isinstance(job.get("error"), dict) else None
            ),
        },
        "artifacts": artifacts,
        "history": history,
        "historyTotal": len(history),
        "historyTruncated": False,
    }, None


def _extract_pdf_part(params: dict[str, Any]) -> tuple[bytes, str] | None:
    msg = params.get("message") or {}
    parts = msg.get("parts") or []
    for part in parts:
        if not isinstance(part, dict):
            continue
        f = part.get("file") if isinstance(part.get("file"), dict) else None
        raw_b64 = (f or {}).get("bytes")
        if raw_b64 and isinstance(raw_b64, str):
            raw_name = str((f or {}).get("name") or "circular.pdf")
            name = raw_name.replace("\\", "/").rsplit("/", 1)[-1]
            try:
                return base64.b64decode(raw_b64, validate=True), name
            except (binascii.Error, ValueError):
                return None
    return None


@router.get("/.well-known/agent-card.json")
def agent_card(request: Request):
    """Publicly discoverable A2A Agent Card (no authentication required)."""
    return JSONResponse(
        content=_build_agent_card(request),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=300"},
    )


@router.post("/a2a")
async def a2a_rpc(request: Request, ctx: SessionCtx = Depends(current_session)):
    """Authenticated A2A JSON-RPC 2.0 endpoint."""
    try:
        body = await request.json()
    except Exception:
        return _rpc_error(None, -32700, "Parse error: invalid JSON.", http_status=400)

    if (
        not isinstance(body, dict)
        or body.get("jsonrpc") != "2.0"
        or not isinstance(body.get("method"), str)
    ):
        req_id = body.get("id") if isinstance(body, dict) else None
        return _rpc_error(req_id, -32600, "Invalid Request.", http_status=400)

    req_id = body.get("id")
    method = body["method"]
    params = body.get("params") if isinstance(body.get("params"), dict) else {}

    if method == "tasks/get":
        task_id = params.get("id")
        if not isinstance(task_id, str) or not task_id:
            return _rpc_error(req_id, -32602, "Invalid params: 'id' is required.")
        job = jobs.load_job(task_id)
        if job is None:
            return _rpc_error(req_id, -32001, f"Task not found: {task_id}")
        skill = params.get("skill") if isinstance(params.get("skill"), str) else None
        payload, err = _task_payload(job, ctx.user, skill=skill)
        if err:
            return _rpc_error(req_id, -32002, err)
        return _rpc_ok(req_id, payload)

    if method == "tasks/cancel":
        denied = _require_analyst(ctx, req_id)
        if denied is not None:
            return denied
        task_id = params.get("id")
        if not isinstance(task_id, str) or not task_id:
            return _rpc_error(req_id, -32602, "Invalid params: 'id' is required.")
        job = jobs.load_job(task_id)
        if job is None:
            return _rpc_error(req_id, -32001, f"Task not found: {task_id}")
        jobs.request_cancel(task_id, ctx.user.id)
        _record_action(ctx.user, "cancel", "", run_id=task_id)
        updated = jobs.load_job(task_id) or job
        payload, err = _task_payload(updated, ctx.user)
        if err:
            return _rpc_error(req_id, -32002, err)
        return _rpc_ok(req_id, payload)

    if method == "message/send":
        # Read-only reference to an existing task stays on current_session.
        existing_id = params.get("taskId") or (params.get("message") or {}).get("taskId")
        if isinstance(existing_id, str) and existing_id:
            job = jobs.load_job(existing_id)
            if job is None:
                return _rpc_error(req_id, -32001, f"Task not found: {existing_id}")
            payload, err = _task_payload(job, ctx.user)
            if err:
                return _rpc_error(req_id, -32002, err)
            return _rpc_ok(req_id, payload)

        # Mutating path (starts a new run): requires analyst role.
        denied = _require_analyst(ctx, req_id)
        if denied is not None:
            return denied

        s = get_settings()
        if not LIMITER.check(f"upload:{ctx.user.id}", s.upload_rate_per_minute):
            return _rpc_error(
                req_id, -32000, "Rate limited. Wait a minute and try again.", http_status=429
            )

        pdf = _extract_pdf_part(params)
        if pdf is None:
            return _rpc_error(
                req_id,
                -32602,
                "Invalid params: provide a base64 PDF file part or an existing taskId.",
            )
        raw_bytes, name = pdf
        try:
            meta = await asyncio.to_thread(uploads.inspect_and_stage, raw_bytes, name, ctx.user.id)
        except uploads.UploadRejected as exc:
            return _rpc_error(req_id, -32602, exc.message)

        allow_duplicate = bool(params.get("allowDuplicate", False))
        dup = _find_duplicate(meta["sha256"])
        if dup and not allow_duplicate:
            return _rpc_error(
                req_id,
                -32004,
                "This exact file was already checked. Open the earlier result or check it again.",
                http_status=409,
                data={"code": "duplicate", "run_id": dup["run_id"]},
            )

        snap = reference.snapshot_for_run()
        run_id = jobs.new_run_id()
        paths = RunPaths(run_id)
        paths.root.mkdir(parents=True, exist_ok=True)
        uploads.consume_staged(meta["token"], ctx.user.id, paths.upload)
        job = {
            "run_id": run_id,
            "display_name": meta["display_name"],
            "sha256": meta["sha256"],
            "size_bytes": meta["size_bytes"],
            "pages": meta["pages"],
            "page_counts": meta["counts"] if meta.get("classify_done") else {},
            "created_by": ctx.user.id,
            "created_by_name": ctx.user.name,
            "created_at": jobs.now_iso(),
            "queued_at": jobs.now_iso(),
            "status": "queued",
            "reference": snap,
            "worker_config": reference.worker_config(snap),
            "events_seq": 0,
            "audit_cursor": 0,
            "trace_id": None,
            "error": None,
        }
        jobs.add_lifecycle(
            job,
            "run_queued",
            "Waiting to start",
            "info",
            {
                "policy_included": snap["policy_included"],
                "policy_reason": snap["policy_reason"],
                "pages": meta["pages"],
            },
        )
        jobs.save_job(job)
        _record_action(ctx.user, "start_check", meta["display_name"], run_id=run_id)
        payload, err = _task_payload(job, ctx.user)
        if err:
            return _rpc_error(req_id, -32002, err)
        return _rpc_ok(req_id, payload)

    return _rpc_error(req_id, -32601, f"Method not found: {method}")
