# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""A2A (Agent2Agent) v1.0 facade: public Agent Card + authenticated JSON-RPC 2.0 & SSE endpoint.

Single-agent facade over the existing compliance application. Adds no new pipeline
capability, no new database schema, and no change to any human-facing route or screen:
delegates strictly to ``uploads``, ``reference``, ``jobs``, ``readmodels``, ``studio``,
``rules``, ``lifecycle``, ``policies``, ``rulebook``, ``issues``, ``overview``, and
``admin``.

Auth supports BOTH modes side by side:
- ``bearerAuth``: dedicated env-configured token (``A2A_BEARER_TOKEN``) with optional
  ISO-8601 expiry (``A2A_BEARER_TOKEN_EXPIRES_AT``) and role (``A2A_BEARER_ROLE``,
  default ``analyst``). A bearer token is never a role bypass: every mutation runs
  the same ``User.can(...)`` check and writes to ``readmodels.actions_log()``.
- ``sessionCookie``: existing HttpOnly ``cc_session`` cookie + ``x-csrf-token`` header
  on POST (unchanged for the web application and cookie-authenticated callers).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from src.api import (
    a2a_compat,
    admin,
    auth,
    issues,
    jobs,
    lifecycle,
    overview,
    policies,
    readmodels,
    reference,
    rulebook,
    rules,
    studio,
    uploads,
    url_fetch,
)
from src.api.auth import LIMITER, SessionCtx
from src.api.config import get_settings
from src.api.sanitize import clean_obj
from src.api.storage import RunPaths
from src.audit.alias import PROVIDERS, _model_alias

log = logging.getLogger("api.a2a")
router = APIRouter(tags=["a2a"])

STREAM_POLL_S = 2.0
STREAM_MAX_S = 1800.0  # after this the stream ends and the caller asks tasks/get
KEEPALIVE_S = 15.0
PAGES_WAIT_S = 15.0

PROTOCOL_VERSION = "1.0"
AGENT_VERSION = "1.2.1"

_STATE_MAP: dict[str, str] = {
    "queued": "submitted",
    "starting": "working",
    "running": "working",
    "succeeded": "completed",
    "cancelled": "canceled",
    "failed": "failed",
}

_TERMINAL_STATES = {"completed", "canceled", "failed"}
_REUSABLE_STATES = {"submitted", "working", "completed"}

_SKILLS: list[dict[str, Any]] = [
    {
        "id": "document_ingest_ocr",
        "name": "Document Ingest, Routing & Run Control",
        "description": (
            "Accepts an externally supplied regulatory circular PDF with no prior UI upload or "
            "registration — either as a direct base64 PDF attachment (A2A v1.0 parts[].raw or "
            "legacy file.bytes) or as a public https:// PDF URL from any host including GitHub "
            "(raw.githubusercontent.com or github.com/.../blob/...pdf, auto-rewritten to raw). "
            "Also accepts HTML-to-PDF pages, routes each page deterministically (text-only, "
            "hybrid, OCR-needed, empty), runs OCR only where needed, deduplicates by SHA-256 "
            "(returning the earlier task), and starts or cancels analysis. "
            "Input: base64 PDF attachment OR public https:// URL OR existing taskId. "
            "Output: A2A task with id, status, full event history, and policy_included snapshot."
        ),
        "examples": [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "SendMessage",
                    "params": {
                        "message": {
                            "messageId": "ex-pdf-attachment",
                            "role": "ROLE_USER",
                            "parts": [
                                {
                                    "raw": "<base64-encoded-pdf-bytes>",
                                    "filename": "circular.pdf",
                                    "mediaType": "application/pdf",
                                }
                            ],
                        }
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "SendMessage",
                    "params": {
                        "message": {
                            "messageId": "ex-github-url",
                            "role": "ROLE_USER",
                            "parts": [
                                {
                                    "url": "https://raw.githubusercontent.com/<org>/<repo>/main/circular.pdf",
                                    "filename": "circular.pdf",
                                }
                            ],
                        }
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "SendStreamingMessage",
                    "params": {
                        "message": {
                            "messageId": "ex-stream-url",
                            "role": "ROLE_USER",
                            "parts": [
                                {
                                    "text": "Analyse https://github.com/<org>/<repo>/blob/main/circular.pdf"
                                }
                            ],
                        }
                    },
                }
            ),
        ],
        "tags": ["ingestion", "routing", "ocr", "url-intake", "provenance"],
        "inputModes": ["application/pdf", "application/json", "text/plain"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "obligation_extraction",
        "name": "Obligation Extraction",
        "description": (
            "Returns structured obligations extracted from segmented clauses, each carrying its "
            "verbatim source quote, page, and clause reference. "
            "Input: {taskId} (optional view: 'requirements' | 'obligations' | 'annex_links'). "
            "Output: JSON obligations/requirements list with quotes and provenance."
        ),
        "tags": ["extraction", "obligations", "quotes"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "blind_verification_and_grounding",
        "name": "Blind Verification & Quote Grounding",
        "description": (
            "Exposes the independent second-reader verification results and deterministic checks: "
            "character-for-character verbatim quote grounding (C1) and exact re-reading of "
            "numbers, dates, percentages, and thresholds (C2). Input: {taskId}. Output: JSON "
            "findings with first/second reader comparison and grounding outcomes."
        ),
        "tags": ["verification", "grounding", "maker-checker"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "adversarial_debate",
        "name": "Adversarial Applicability Debate",
        "description": (
            "Returns advocate, challenger, and adjudicator arguments and rulings where the two "
            "readers disagreed on applicability. Never auto-approves. Input: {taskId}. "
            "Output: JSON debate records per obligation."
        ),
        "tags": ["debate", "applicability", "adjudication"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "policy_and_rule_comparison",
        "name": "Three-Way Policy & Rule Comparison",
        "description": (
            "Compares the circular, the bank's written policy, and the live rule — including "
            "policy-vs-live-rule drift detection. When policy is unavailable, explicitly reports "
            "not_checked/not_compared with policy_included and policy_reason. "
            "Input: {taskId}. Output: JSON three-way comparisons summary and reference snapshot."
        ),
        "tags": ["comparison", "drift", "policy", "rules"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "gap_analysis_and_change_intents",
        "name": "Gap Analysis, Change Intents & Review",
        "description": (
            "Lists non-executable Change Intents explaining gaps against policy and live rules, "
            "plus review state. Supports human/agent-authorized review decisions when permitted "
            "by role. Input: {taskId, action?: 'list'|'reviews'}. "
            "Output: JSON Change Intents and review state."
        ),
        "tags": ["gaps", "change-intents", "human-review"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "audit_chain_verification",
        "name": "Audit Chain Verification",
        "description": (
            "Verifies the append-only SHA-256 hash-chained audit log for a run (or returns the "
            "lifecycle audit trail) and reports chain integrity. "
            "Input: {taskId} (or omit taskId with action='lifecycle_audit'). "
            "Output: JSON verification result (verified, length, broken_at)."
        ),
        "tags": ["audit", "integrity", "hash-chain"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "page_inspection",
        "name": "Page Inspection & Diagnostics",
        "description": (
            "Returns per-page diagnostics: native vs OCR routing bucket, OCR confidence, clause "
            "boundaries, and text fragments. Input: {taskId, page?: int}. "
            "Output: JSON page summary table or single-page detail."
        ),
        "tags": ["diagnostics", "pages", "provenance"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "rule_registry_and_drafts",
        "name": "Rule Registry & Draft Versions",
        "description": (
            "Lists all bank rules, fetches a live rule definition, lists version history for a "
            "rule, and exposes draft creation metadata. "
            "Input: {action?: 'list'|'get'|'versions', ruleId?: str}. "
            "Output: JSON rules, live rule definitions, or version history."
        ),
        "tags": ["rules", "registry", "drafts", "versions"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "rule_lifecycle_rollout",
        "name": "Rule Lifecycle: Backtest, Gate 2, Shadow, Rollout & Rollback",
        "description": (
            "Covers the end-to-end promotion lifecycle after a draft exists: backtest scoring, "
            "Gate 2 three-signature queue and status (compliance, risk, it), shadow-run status, "
            "staged rollout progress, cohort assignment, and lifecycle audit. "
            "Input: {action: 'gate2_waiting'|'gate2'|'backtest'|'shadow'|'rollout'|'cohort', "
            "ruleId?: str, version?: int}. Output: JSON lifecycle state."
        ),
        "tags": ["lifecycle", "backtest", "gate2", "shadow", "rollout", "rollback"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "bank_policy_store",
        "name": "Bank Policy Store",
        "description": (
            "Lists stored bank policies available for analysis or administered by admins, "
            "including status, version, clause count, and embedding status. "
            "Input: {action?: 'available'|'list'}. Output: JSON list of policies."
        ),
        "tags": ["policy", "store", "reference"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "rulebook_monitoring",
        "name": "Rulebook Monitoring & Updates",
        "description": (
            "Lists monitored rulebook entries and pending regulatory updates. "
            "Input: {action?: 'entries'|'updates'}. Output: JSON rulebook entries or updates."
        ),
        "tags": ["rulebook", "monitoring", "updates"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "compliance_issues",
        "name": "Compliance Issues Tracking",
        "description": (
            "Lists and inspects compliance issues raised against rules or rollouts. "
            "Input: {action?: 'list'|'get', issueId?: str}. Output: JSON issues list or detail."
        ),
        "tags": ["issues", "incidents", "governance"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
    {
        "id": "role_overview_and_metrics",
        "name": "Per-Role Overview, Metrics & Costs",
        "description": (
            "Shows what waits on each role (changes, rule paths, rollouts), run execution metrics, "
            "per-call records (alias-only), cost estimates, and multi-run trend. "
            "Input: {action?: 'changes'|'paths'|'rollouts'|'trend'|'metrics'|'calls'|'costs'|"
            "'admin_dashboard', taskId?: str}. Output: JSON overview or metrics payload."
        ),
        "tags": ["overview", "metrics", "costs", "dashboard"],
        "inputModes": ["application/json"],
        "outputModes": ["application/json", "text/plain"],
    },
]

# Routes intentionally excluded from A2A agent skills (documented in report):
# - /api/auth/login, /api/auth/logout, /api/auth/me, /api/auth/session (human session auth)
# - /api/health (infrastructure probe)
# - /api/demo/users (UI sign-in demo picker)
# - /api/studio/runs/{run_id}/pages/{page}/image (binary PNG image for UI viewer)
# - /{full_path:path} (SPA catch-all)
# - /.well-known/agent-card.json, /a2a (this A2A facade itself)


# ---------------------------------------------------------------------- Auth helpers


def _bearer_config() -> tuple[str, str | None, str]:
    token = os.environ.get("A2A_BEARER_TOKEN", "").strip()
    expires_raw = os.environ.get("A2A_BEARER_TOKEN_EXPIRES_AT", "").strip() or None
    role = os.environ.get("A2A_BEARER_ROLE", "analyst").strip().lower() or "analyst"
    return token, expires_raw, role


def _is_expired(expires_raw: str | None) -> bool:
    if not expires_raw:
        return False
    try:
        ts = expires_raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return datetime.now(UTC) >= dt
    except ValueError:
        log.warning("A2A_BEARER_TOKEN_EXPIRES_AT is not valid ISO-8601; treating as expired")
        return True


def _authenticate_request(
    request: Request, req_id: Any = None
) -> tuple[SessionCtx | None, JSONResponse | None]:
    """Authenticate via Bearer token OR existing HttpOnly session cookie (+ CSRF)."""
    auth_header = request.headers.get("authorization")
    if auth_header is not None:
        parts = auth_header.strip().split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            return None, _rpc_error(
                req_id,
                -32001,
                "Invalid Authorization header. Expected 'Bearer <token>'.",
                http_status=401,
            )
        presented = parts[1].strip()
        expected, expires_raw, role = _bearer_config()
        if not expected:
            return None, _rpc_error(
                req_id,
                -32001,
                "Bearer token authentication is not configured on this server.",
                http_status=401,
            )
        if not hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8")):
            return None, _rpc_error(req_id, -32001, "Invalid bearer token.", http_status=401)
        if _is_expired(expires_raw):
            return None, _rpc_error(req_id, -32001, "Bearer token has expired.", http_status=401)
        # Validate role against known roles; never silently elevate unknown role.
        if role not in auth.ROLE_RANK:
            role = "viewer"
        user = auth.User(
            id="a2a-agent",
            email="a2a-agent@local",
            name="A2A Agent",
            role=role,  # type: ignore[arg-type]
        )
        return SessionCtx(user=user, csrf=""), None

    # Fallback: existing session cookie + CSRF header (unchanged human/session path).
    try:
        ctx = auth.current_session(request)
        return ctx, None
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        msg = str(detail.get("message") or "Please sign in.")
        return None, _rpc_error(req_id, -32001, msg, http_status=exc.status_code)


def _record_action(
    user: auth.User, action: str, detail: str = "", run_id: str | None = None
) -> None:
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
    log.info("user action", extra={"user_id": user.id, "run_id": run_id, "action": action})


def _require_role(ctx: SessionCtx, role: str, req_id: Any) -> JSONResponse | None:
    try:
        allowed = ctx.user.can(role)  # type: ignore[arg-type]
    except KeyError:
        allowed = False
    if not allowed:
        return _rpc_error(req_id, -32003, "Your role does not allow this.", http_status=403)
    return None


def _find_duplicate(sha256: str) -> dict[str, Any] | None:
    for j in jobs.list_jobs():
        if j.get("sha256") == sha256 and _STATE_MAP.get(j.get("status", "")) in _REUSABLE_STATES:
            return j
    return None


def _latest_finished() -> str | None:
    done = [j for j in jobs.list_jobs() if j.get("status") == "succeeded"]
    return max(done, key=lambda j: j.get("created_at", ""))["run_id"] if done else None


# ---------------------------------------------------------------------- Telemetry


def _expose_model_names() -> bool:
    return os.environ.get("A2A_EXPOSE_MODEL_NAMES", "0").strip().lower() in ("1", "true", "yes")


def _alias_to_real_model_map() -> dict[str, str]:
    """Reverse map ``model-<hash6> -> real model id`` from ``config/models.toml``.

    Used only when ``A2A_EXPOSE_MODEL_NAMES=1`` so run artefacts remain strictly aliased.
    """
    import tomllib
    from pathlib import Path

    toml_path = Path(__file__).resolve().parents[2] / "config" / "models.toml"
    rev: dict[str, str] = {}
    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except OSError:
        return rev

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("model", "fallback_model") and isinstance(v, str) and v.strip():
                    rev[_model_alias(v)] = v
                walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return rev


def _resolved_model_labels(rec: dict[str, Any], art_models: dict[str, Any]) -> list[str]:
    """Return real (aliased by default) model labels for an llm_record.

    Never falls back to the bare slot name (e.g. 'a1'). Reads ``rec['model']``
    if present, otherwise resolves from ``artifact['models'][slot]``.
    """
    raw_model = rec.get("model")
    if isinstance(raw_model, str) and raw_model.strip():
        lbl = _alias_model_name(raw_model, rec.get("provider"))
        return [lbl] if lbl else []

    slot_name = str(rec.get("slot") or "")
    slot_info = art_models.get(slot_name) if slot_name and isinstance(art_models, dict) else None
    if not isinstance(slot_info, dict):
        return []
    prov = slot_info.get("provider")
    resolved = slot_info.get("all_resolved")
    candidates: list[str] = []
    if isinstance(resolved, list):
        candidates = [str(x) for x in resolved if isinstance(x, str) and x.strip()]
    if not candidates and isinstance(slot_info.get("configured"), str):
        candidates = [slot_info["configured"]]
    rev_map = _alias_to_real_model_map() if _expose_model_names() else {}
    out: list[str] = []
    for cand in candidates:
        if _expose_model_names():
            lbl = rev_map.get(cand, cand)
        elif isinstance(prov, str) and prov.strip():
            prov_alias = PROVIDERS.get(prov.lower(), prov) if prov.lower() in PROVIDERS else prov
            lbl = cand if "/" in cand else f"{prov_alias}/{cand}"
        else:
            lbl = cand
        if lbl and lbl not in out:
            out.append(lbl)
    return out


def _alias_model_name(raw_model: str | None, raw_provider: str | None = None) -> str | None:
    if not raw_model and not raw_provider:
        return None
    if _expose_model_names():
        return str(raw_model or raw_provider)
    if raw_provider and raw_provider.lower() in PROVIDERS:
        prov_alias = PROVIDERS[raw_provider.lower()]
        if raw_model:
            return f"{prov_alias}/{_model_alias(raw_model)}"
        return prov_alias
    if raw_model:
        low = raw_model.lower()
        for k, v in PROVIDERS.items():
            if k in low:
                return f"{v}/{_model_alias(raw_model)}"
        # Already aliased (e.g. 'service-c' / 'model-abc123' / 'a1')? Keep as-is.
        if low.startswith(("service-", "model-")) or low in ("a1", "a2", "a3", "a4", "a5", "mid"):
            return raw_model
        return _model_alias(raw_model)
    return None


def _task_elapsed_ms(art: dict[str, Any] | None, run_id: str) -> int | None:
    """Return the task's actual measured elapsed execution time in ms, or None."""
    raw = (art or {}).get("elapsed_ms")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
        return int(round(raw))
    job = jobs.load_job(run_id) or {}
    started = job.get("started_at")
    finished = job.get("finished_at")
    if isinstance(started, str) and isinstance(finished, str):
        try:
            t0 = datetime.fromisoformat(started.replace("Z", "+00:00"))
            t1 = datetime.fromisoformat(finished.replace("Z", "+00:00"))
            ms = round((t1 - t0).total_seconds() * 1000)
            if ms > 0:
                return int(ms)
        except ValueError:
            pass
    return None


def _build_telemetry(
    started_mono: float,
    *,
    run_id: str | None = None,
    include_run_llm: bool = False,
) -> dict[str, Any]:
    """Build per-request telemetry adhering to mentor's omit-unavailable rule.

    - For direct read-only queries, emits real measured HTTP request ``duration_ms``.
    - For task responses (``include_run_llm=True``), emits the task's own elapsed
      execution time (from ``artifact.elapsed_ms`` or ``finished_at - started_at``),
      or omits ``duration_ms`` if unavailable (never emitting an artificial ``0``).
    - Reads combined ``tokens`` when split ``input_tokens``/``output_tokens`` are
      absent so ``total_tokens`` is reported without inventing a split.
    - Never emits artificial zeros for unmeasured fields.
    """
    if not (include_run_llm and run_id):
        elapsed_ms = max(0, round((time.monotonic() - started_mono) * 1000))
        return {"duration_ms": elapsed_ms}

    art = readmodels.load_artifact(run_id)
    tel: dict[str, Any] = {}
    task_ms = _task_elapsed_ms(art, run_id)
    if task_ms is not None:
        tel["duration_ms"] = task_ms

    records = (art or {}).get("llm_records") or []
    if not isinstance(records, list) or not records:
        return tel

    in_tok = 0
    out_tok = 0
    total_tok = 0
    has_in = False
    has_out = False
    has_total = False
    has_cost = False
    cost_sum = 0.0
    models_seen: list[str] = []
    by_agent: dict[str, dict[str, Any]] = {}

    art_models = (art or {}).get("models") if isinstance((art or {}).get("models"), dict) else {}

    for rec in records:
        if not isinstance(rec, dict):
            continue
        it = rec.get("input_tokens") or rec.get("prompt_tokens")
        ot = rec.get("output_tokens") or rec.get("completion_tokens")
        tt = rec.get("tokens") if not (it or ot) else rec.get("total_tokens")
        if isinstance(it, (int, float)) and not isinstance(it, bool):
            in_tok += int(it)
            has_in = True
        if isinstance(ot, (int, float)) and not isinstance(ot, bool):
            out_tok += int(ot)
            has_out = True
        if isinstance(tt, (int, float)) and not isinstance(tt, bool):
            total_tok += int(tt)
            has_total = True
        elif (
            isinstance(it, (int, float))
            and not isinstance(it, bool)
            and isinstance(ot, (int, float))
            and not isinstance(ot, bool)
        ):
            total_tok += int(it) + int(ot)
            has_total = True
        c = rec.get("estimated_cost_usd")
        if isinstance(c, (int, float)) and not isinstance(c, bool):
            cost_sum += float(c)
            has_cost = True
        m_labels = _resolved_model_labels(rec, art_models)
        for m_label in m_labels:
            if m_label not in models_seen:
                models_seen.append(m_label)

        agent_name = str(rec.get("agent") or rec.get("slot") or rec.get("stage") or "agent")
        slot = by_agent.setdefault(
            agent_name,
            {
                "name": agent_name,
                "llm_calls": 0,
                "_in": 0,
                "_out": 0,
                "_total": 0,
                "_has_in": False,
                "_has_out": False,
                "_has_total": False,
                "_cost": 0.0,
                "_has_cost": False,
                "_dur": 0,
                "_has_dur": False,
                "_models": [],
            },
        )
        slot["llm_calls"] += 1
        if isinstance(it, (int, float)) and not isinstance(it, bool):
            slot["_in"] += int(it)
            slot["_has_in"] = True
        if isinstance(ot, (int, float)) and not isinstance(ot, bool):
            slot["_out"] += int(ot)
            slot["_has_out"] = True
        if isinstance(tt, (int, float)) and not isinstance(tt, bool):
            slot["_total"] += int(tt)
            slot["_has_total"] = True
        elif (
            isinstance(it, (int, float))
            and not isinstance(it, bool)
            and isinstance(ot, (int, float))
            and not isinstance(ot, bool)
        ):
            slot["_total"] += int(it) + int(ot)
            slot["_has_total"] = True
        if isinstance(c, (int, float)) and not isinstance(c, bool):
            slot["_cost"] += float(c)
            slot["_has_cost"] = True
        lat = rec.get("latency_ms") or rec.get("duration_ms")
        if isinstance(lat, (int, float)) and not isinstance(lat, bool):
            slot["_dur"] += int(round(lat))
            slot["_has_dur"] = True
        for m_label in m_labels:
            if m_label not in slot["_models"]:
                slot["_models"].append(m_label)

    tel["llm_calls"] = len(records)
    if has_in:
        tel["input_tokens"] = in_tok
    if has_out:
        tel["output_tokens"] = out_tok
    if has_total:
        tel["total_tokens"] = total_tok
    if has_cost:
        tel["estimated_cost_usd"] = round(cost_sum, 6)
    if models_seen:
        tel["models_used"] = models_seen
    if by_agent:
        agents_out: list[dict[str, Any]] = []
        for slot in by_agent.values():
            entry: dict[str, Any] = {"name": slot["name"], "llm_calls": slot["llm_calls"]}
            if slot["_has_in"]:
                entry["input_tokens"] = slot["_in"]
            if slot["_has_out"]:
                entry["output_tokens"] = slot["_out"]
            if slot["_has_total"]:
                entry["total_tokens"] = slot["_total"]
            if slot["_models"]:
                entry["models_used"] = slot["_models"]
            if slot["_has_cost"]:
                entry["estimated_cost_usd"] = round(slot["_cost"], 6)
            if slot["_has_dur"]:
                entry["duration_ms"] = slot["_dur"]
            agents_out.append(entry)
        tel["agents_invoked"] = len(agents_out)
        tel["agents"] = agents_out

    return tel


# ---------------------------------------------------------------------- Card & JSON-RPC helpers


def _build_agent_card(request: Request) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    card: dict[str, Any] = {
        "name": "Circular Compliance Orchestrator",
        "description": (
            "Single-agent A2A v1.0 facade over the full regulatory circular compliance lifecycle: "
            "PDF and public https:// URL intake, deterministic page routing and OCR, obligation "
            "extraction with blind verification and verbatim quote grounding, adversarial debate, "
            "three-way circular/policy/rule comparison and drift detection, Change Intents, rule "
            "registry and drafts, backtest scoring, Gate 2 three-signature approvals, shadow runs, "
            "staged rollout and rollback, bank policy store, rulebook monitoring, compliance "
            "issues, per-role overviews, page diagnostics, and SHA-256 hash-chained audit "
            "verification. Send a plain sentence, a public https:// link to a circular, or the "
            "fields 'skill', 'action', 'taskId' and 'ruleId' (in params, in message.metadata or "
            "in a data part). Reading and analysing only: approvals and rollout need a person."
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
            "streaming": True,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "securitySchemes": {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "description": (
                    "Dedicated long-lived bearer token configured via A2A_BEARER_TOKEN "
                    "(with optional A2A_BEARER_TOKEN_EXPIRES_AT and A2A_BEARER_ROLE)."
                ),
            },
            "sessionCookie": {
                "type": "apiKey",
                "in": "cookie",
                "name": auth.SESSION_COOKIE,
                "description": (
                    "Authenticated session cookie issued by /api/auth/login, paired "
                    "with the x-csrf-token header on POST /a2a requests."
                ),
            },
        },
        "security": [{"bearerAuth": []}, {"sessionCookie": []}],
        "defaultInputModes": ["application/pdf", "application/json", "text/plain"],
        "defaultOutputModes": ["application/json", "text/plain"],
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


def _make_message_result(
    summary_text: str,
    data: Any,
    telemetry: dict[str, Any],
    *,
    skill: str | None = None,
) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "role": "agent",
        "parts": [
            {"kind": "text", "text": summary_text},
            {"kind": "data", "data": _to_jsonable(data)},
        ],
        "metadata": {"telemetry": telemetry},
    }
    if skill:
        msg["metadata"]["skill"] = skill
    return {"message": msg}


def _task_payload(
    job: dict[str, Any],
    user: auth.User,
    *,
    skill: str | None = None,
    telemetry: dict[str, Any] | None = None,
    extra_meta: dict[str, Any] | None = None,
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
        elif skill in (
            "obligation_extraction",
            "blind_verification_and_grounding",
            "adversarial_debate",
        ):
            data = readmodels.requirements(run_id)
        elif skill == "page_inspection":
            data = studio.pages_table(run_id, SessionCtx(user=user, csrf=""))
        else:
            data = readmodels.run_summary(job, user, auth.user_names())
        artifacts.append(
            {
                "artifactId": f"{run_id}:{skill or 'summary'}",
                "name": skill or "run_summary",
                "parts": [{"kind": "data", "data": _to_jsonable(data)}],
            }
        )

    metadata: dict[str, Any] = {}
    if telemetry is not None:
        metadata["telemetry"] = telemetry
    if extra_meta:
        metadata.update(extra_meta)

    task: dict[str, Any] = {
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
        "metadata": metadata,
    }
    # Mirror task telemetry at result.task.metadata.telemetry (mentor's literal path)
    # alongside top-level result.metadata.telemetry (A2A 1.0 flat Task shape).
    if telemetry is not None:
        task["task"] = {
            "id": run_id,
            "status": task["status"],
            "metadata": {"telemetry": telemetry},
        }
    return task, None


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


def _extract_url(params: dict[str, Any]) -> str | None:
    direct = params.get("url")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    msg = params.get("message") or {}
    for part in msg.get("parts") or []:
        if not isinstance(part, dict):
            continue
        f = part.get("file") if isinstance(part.get("file"), dict) else None
        uri = (f or {}).get("uri")
        if isinstance(uri, str) and uri.strip():
            return uri.strip()
        d = part.get("data") if isinstance(part.get("data"), dict) else None
        if isinstance((d or {}).get("url"), str) and d["url"].strip():
            return d["url"].strip()
    return None


def _wait_for_pages(run_id: str, ctx: SessionCtx) -> Any:
    """The page table. The first call starts the work, so wait a little for it to finish."""
    job = jobs.load_job(run_id) or {}
    if job.get("pdf_object_key"):
        from src.db.stores.pg_blobs import materialize_blob

        materialize_blob(job["pdf_object_key"], RunPaths(run_id).upload)
    table = studio.pages_table(run_id, ctx)
    deadline = time.monotonic() + PAGES_WAIT_S
    while not table.ready and RunPaths(run_id).upload.is_file() and time.monotonic() < deadline:
        time.sleep(0.5)
        table = studio.pages_table(run_id, ctx)
    return table


def _dispatch_skill_query(
    skill: str,
    params: dict[str, Any],
    ctx: SessionCtx,
    started_mono: float,
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    """Execute direct read-only skill queries and return A2A Message with telemetry."""
    action = str(params.get("action") or "").strip().lower()
    task_id = params.get("taskId") or params.get("id")
    rule_id = params.get("ruleId") or params.get("rule_id")
    version = params.get("version")

    try:
        if skill == "rule_registry_and_drafts":
            if action == "versions" and isinstance(rule_id, str) and rule_id:
                data = rules.list_rule_versions(rule_id, ctx)
                text = f"Returned version history for rule {rule_id}."
            elif action == "get" and isinstance(rule_id, str) and rule_id:
                data = rules.get_live_rule(rule_id, ctx)
                text = f"Returned live rule {rule_id}."
            else:
                data = rules.list_rules(ctx)
                text = "Returned registered rules."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "rule_lifecycle_rollout":
            store = lifecycle.get_store()
            gen = lifecycle.get_ledger()
            ledger = next(gen)
            try:
                if action == "gate2" and isinstance(rule_id, str) and version is not None:
                    data = lifecycle.get_gate2(rule_id, int(version), ctx, store, ledger)
                    text = f"Returned Gate 2 status for {rule_id} v{version}."
                elif action == "backtest" and isinstance(rule_id, str) and version is not None:
                    data = lifecycle.get_scoring(rule_id, int(version), ctx, ledger)
                    text = f"Returned backtest scoring for {rule_id} v{version}."
                elif action == "shadow" and isinstance(rule_id, str) and version is not None:
                    data = lifecycle.get_shadow(rule_id, int(version), ctx, store, ledger)
                    text = f"Returned shadow status for {rule_id} v{version}."
                elif action == "rollout" and isinstance(rule_id, str):
                    data = lifecycle.get_rollout(rule_id, ctx, store, ledger)
                    text = f"Returned rollout status for {rule_id}."
                elif action == "cohort" and isinstance(rule_id, str):
                    data = lifecycle.get_cohort(rule_id, ctx, store, ledger)
                    text = f"Returned rollout cohort for {rule_id}."
                else:
                    data = lifecycle.get_gate2_waiting(ctx, store, ledger)
                    text = "Returned rules waiting for Gate 2 sign-off."
            finally:
                try:
                    next(gen)
                except StopIteration:
                    pass
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "bank_policy_store":
            if action == "list":
                denied = _require_role(ctx, "admin", params.get("_req_id"))
                if denied is not None:
                    return None, denied
                data = policies.list_policies(ctx)
                text = "Returned all stored bank policies."
            else:
                denied = _require_role(ctx, "analyst", params.get("_req_id"))
                if denied is not None:
                    return None, denied
                data = policies.policies_to_choose(ctx)
                text = "Returned bank policies available for analysis."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "rulebook_monitoring":
            if action == "updates":
                data = rulebook.list_updates(decision=params.get("status"), ctx=ctx)
                text = "Returned rulebook updates."
            else:
                data = rulebook.list_entries(ctx)
                text = "Returned rulebook entries."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "compliance_issues":
            issue_id = params.get("issueId") or params.get("issue_id")
            if action == "get" and isinstance(issue_id, str) and issue_id:
                data = issues.get_issue(issue_id, ctx)
                text = f"Returned compliance issue {issue_id}."
            else:
                data = issues.list_issues(status=params.get("status"), ctx=ctx)
                text = "Returned compliance issues."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "role_overview_and_metrics":
            if action == "paths":
                with contextmanager(lifecycle.get_ledger)() as ledger:
                    data = overview.rule_paths(ctx, lifecycle.get_store(), ledger)
                text = "Returned rule lifecycle paths."
            elif action == "rollouts":
                with contextmanager(lifecycle.get_ledger)() as ledger:
                    data = overview.all_rollouts(ctx, lifecycle.get_store(), ledger)
                text = "Returned active rollouts."
            elif action == "trend":
                data = studio.trend(ctx)
                text = "Returned multi-run studio trend."
            elif action == "admin_dashboard":
                data = admin.admin_dashboard(ctx)
                text = "Returned admin dashboard summary."
            elif action in ("metrics", "calls", "costs") and isinstance(task_id, str) and task_id:
                if action == "metrics":
                    data = studio.metrics(task_id, ctx)
                elif action == "calls":
                    data = studio.calls(task_id, ctx)
                else:
                    data = studio.run_costs(task_id, ctx)
                text = f"Returned {action} for run {task_id}."
                tel = _build_telemetry(started_mono, run_id=task_id, include_run_llm=True)
                return _make_message_result(text, data, tel, skill=skill), None
            else:
                data = overview.all_changes(ctx)
                text = "Returned pending changes awaiting review."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

        if skill == "audit_chain_verification" and action == "lifecycle_audit":
            data = lifecycle.get_lifecycle_audit(ctx)
            tel = _build_telemetry(started_mono)
            return _make_message_result(
                "Returned lifecycle audit trail.", data, tel, skill=skill
            ), None

        if skill == "page_inspection" and isinstance(task_id, str) and task_id:
            page_num = params.get("page")
            table = _wait_for_pages(task_id, ctx)
            if not table.ready:
                data = table
                text = (
                    f"Page details for {task_id} are not ready. If a second call in a minute is "
                    "also empty, the PDF of this analysis is not stored on this server."
                )
            elif isinstance(page_num, int) and page_num >= 1:
                data = studio.page_detail(task_id, page_num, ctx)
                text = f"Returned page {page_num} diagnostics for {task_id}."
            else:
                data = table
                text = f"Returned page diagnostics table for {task_id}."
            tel = _build_telemetry(started_mono)
            return _make_message_result(text, data, tel, skill=skill), None

    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)}
        return None, _rpc_error(
            params.get("_req_id"),
            -32002,
            str(detail.get("message") or detail),
            # "Not found" and "not ready" are answers. A 4xx would hide them from A2A clients.
            http_status=200 if exc.status_code in (404, 409) else exc.status_code,
        )

    known = ", ".join(s["id"] for s in _SKILLS)
    return None, _rpc_error(
        params.get("_req_id"),
        -32602,
        f"Unsupported skill/action combination: skill={skill!r}, action={action!r}. "
        f"Known skills: {known}.",
    )


def _existing_task(
    job: dict[str, Any],
    ctx: SessionCtx,
    params: dict[str, Any],
    extra_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    skill = params.get("skill") if isinstance(params.get("skill"), str) else None
    if params.get("_used_latest"):
        extra_meta = {**(extra_meta or {}), "note": "No taskId was given: latest finished task."}
    tel = _build_telemetry(
        time.monotonic(),
        run_id=job["run_id"],
        include_run_llm=(job.get("status") == "succeeded"),
    )
    return _task_payload(job, ctx.user, skill=skill, telemetry=tel, extra_meta=extra_meta)


async def _start_run_from_bytes(
    raw_bytes: bytes,
    name: str,
    params: dict[str, Any],
    ctx: SessionCtx,
    req_id: Any,
    started_mono: float,
    extra_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    s = get_settings()
    if not LIMITER.check(f"upload:{ctx.user.id}", s.upload_rate_per_minute):
        return None, _rpc_error(
            req_id, -32000, "Rate limited. Wait a minute and try again.", http_status=429
        )
    try:
        meta = await asyncio.to_thread(uploads.inspect_and_stage, raw_bytes, name, ctx.user.id)
    except uploads.UploadRejected as exc:
        return None, _rpc_error(req_id, -32602, exc.message)

    if str(params.get("allowDuplicate", "")).lower() not in ("true", "1"):
        dup = await asyncio.to_thread(_find_duplicate, meta["sha256"])
        if dup:
            # An agent that asks twice wants the result, not a refusal.
            payload, err = await asyncio.to_thread(
                _existing_task,
                dup,
                ctx,
                params,
                {
                    **(extra_meta or {}),
                    "duplicate": True,
                    "note": "This exact file was already analysed, so this is the earlier task. "
                    "Send allowDuplicate: true to analyse it again.",
                },
            )
            return (None, _rpc_error(req_id, -32002, err)) if err else (payload, None)

    snap = reference.snapshot_for_run()
    run_id = jobs.new_run_id()
    paths = RunPaths(run_id)
    paths.root.mkdir(parents=True, exist_ok=True)
    uploads.consume_staged(meta["token"], ctx.user.id, paths.upload)
    from src.db.stores.pg_blobs import put_blob, run_pdf_key

    pdf_key = run_pdf_key(run_id)
    stored_blob = put_blob(pdf_key, paths.upload.read_bytes(), content_type="application/pdf")
    job = {
        "run_id": run_id,
        "owner": jobs.owner_id(),
        "pdf_object_key": pdf_key if stored_blob else None,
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
    tel = _build_telemetry(started_mono)
    payload, err = _task_payload(job, ctx.user, telemetry=tel, extra_meta=extra_meta)
    if err:
        return None, _rpc_error(req_id, -32002, err)
    return payload, None


def _sse_frame(req_id: Any, result: dict[str, Any]) -> str:
    body = {"jsonrpc": "2.0", "id": req_id, "result": clean_obj(result)}
    return f"data: {json.dumps(body, separators=(',', ':'))}\n\n"


def _sse_error_frame(req_id: Any, code: int, message: str) -> str:
    body = {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": clean_obj(message)}}
    return f"data: {json.dumps(body, separators=(',', ':'))}\n\n"


# ---------------------------------------------------------------------- Routes


@router.get("/.well-known/agent-card.json")
def agent_card(request: Request):
    """Publicly discoverable A2A v1.0 Agent Card (no authentication required)."""
    return JSONResponse(
        content=_build_agent_card(request),
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=300"},
    )


@router.post("/a2a")
async def a2a_rpc(request: Request):
    """Authenticated A2A JSON-RPC 2.0 endpoint (Bearer token OR session cookie)."""
    started_mono = time.monotonic()

    try:
        body = await request.json()
    except Exception:
        # Still require auth? Malformed JSON gets standard -32700 only after auth check.
        ctx, auth_err = _authenticate_request(request, None)
        if auth_err is not None:
            return auth_err
        return _rpc_error(None, -32700, "Parse error: invalid JSON.", http_status=400)

    req_id = body.get("id") if isinstance(body, dict) else None
    ctx, auth_err = _authenticate_request(request, req_id)
    if auth_err is not None or ctx is None:
        return auth_err

    if (
        not isinstance(body, dict)
        or body.get("jsonrpc") != "2.0"
        or not isinstance(body.get("method"), str)
    ):
        return _rpc_error(req_id, -32600, "Invalid Request.", http_status=400)

    raw_params = body.get("params") if isinstance(body.get("params"), dict) else {}
    try:
        method, params, v1 = a2a_compat.normalise(body["method"], raw_params)
        params["_req_id"] = req_id
        if method in ("message/stream", "tasks/resubscribe"):
            if method == "tasks/resubscribe":
                params = {"taskId": params.get("id"), "_req_id": req_id}
            return StreamingResponse(
                _stream(params, ctx, req_id, started_mono, v1),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        result, err_resp = await _serve(method, params, ctx, req_id, started_mono)
        if err_resp is not None:
            return err_resp
        return _rpc_ok(req_id, a2a_compat.to_v1(result, method) if v1 else result)
    except Exception:
        log.exception("a2a call failed")
        return _rpc_error(req_id, -32603, "Internal error. The call failed on our side.")


def _need_task(params: dict[str, Any], req_id: Any) -> JSONResponse | None:
    """Give a question about "the analysis" the latest finished one when none was named."""
    skill, action = params.get("skill"), params.get("action")
    about_a_task = (
        (skill in a2a_compat.TASK_SKILLS and action != "lifecycle_audit")
        or (skill == "role_overview_and_metrics" and action in ("metrics", "calls", "costs"))
        or params.get("_latest")
    )
    if params.get("taskId") or not about_a_task:
        return None
    latest = _latest_finished()
    if latest is None:
        return _rpc_error(
            req_id,
            -32602,
            "There is no finished analysis yet. Send a PDF or a public https:// URL.",
        )
    params["taskId"], params["_used_latest"] = latest, True
    return None


# These skills answer from their own store, even when a task is named beside them.
_DIRECT_SKILLS = frozenset(
    {
        "rule_registry_and_drafts",
        "rule_lifecycle_rollout",
        "bank_policy_store",
        "rulebook_monitoring",
        "compliance_issues",
        "role_overview_and_metrics",
        "page_inspection",
    }
)


def _get_task(
    task_id: Any, params: dict[str, Any], ctx: SessionCtx, req_id: Any
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    if not isinstance(task_id, str) or not task_id:
        return None, _rpc_error(req_id, -32602, "Invalid params: 'id' is required.")
    job = jobs.load_job(task_id)
    if job is None:
        return None, _rpc_error(req_id, -32001, f"Task not found: {task_id}")
    payload, err = _existing_task(job, ctx, params)
    return (None, _rpc_error(req_id, -32002, err)) if err else (payload, None)


def _list_tasks(params: dict[str, Any]) -> dict[str, Any]:
    items = sorted(jobs.list_jobs(), key=lambda j: j.get("created_at", ""), reverse=True)
    size = params.get("pageSize")
    size = min(int(size), 50) if isinstance(size, (int, float)) and size >= 1 else 20
    shown = [
        {
            "id": j["run_id"],
            "status": {
                "state": _STATE_MAP.get(j.get("status", ""), "working"),
                "timestamp": j.get("finished_at") or j.get("started_at") or j.get("created_at"),
                "message": None,
            },
            "artifacts": [],
            "metadata": {"display_name": j.get("display_name")},
        }
        for j in items[:size]
    ]
    return {"tasks": shown, "nextPageToken": "", "pageSize": size, "totalSize": len(items)}


def _answer_without_run(
    params: dict[str, Any], ctx: SessionCtx, req_id: Any, started_mono: float
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    """Answer a question from stored results. Runs in a worker thread: it reads the database."""
    note = params.get("_refusal") or params.get("_help")
    if note:
        skills = [{"id": s["id"], "name": s["name"]} for s in _SKILLS]
        return _make_message_result(note, {"skills": skills}, _build_telemetry(started_mono)), None
    for field in ("version", "page"):
        if params.get(field) is not None:
            try:
                params[field] = int(params[field])
            except (TypeError, ValueError):
                return None, _rpc_error(req_id, -32602, f"'{field}' must be a whole number.")
    missing = _need_task(params, req_id)
    if missing is not None:
        return None, missing
    skill, task_id = params.get("skill"), params.get("taskId")
    if not isinstance(skill, str):
        skill = None
    if skill == "document_ingest_ocr" and not task_id:
        return None, _rpc_error(
            req_id, -32602, "This skill needs a base64 PDF file part or a public https:// URL."
        )
    if skill and (not task_id or skill in _DIRECT_SKILLS):
        return _dispatch_skill_query(skill, params, ctx, started_mono)
    return _get_task(task_id, params, ctx, req_id)


async def _start_run(
    params: dict[str, Any], ctx: SessionCtx, req_id: Any, started_mono: float
) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    """Start a run from a base64 PDF or a public URL. This costs model calls: analyst only."""
    denied = _require_role(ctx, "analyst", req_id)
    if denied is not None:
        return None, denied
    pdf, url = _extract_pdf_part(params), _extract_url(params)
    extra_meta: dict[str, Any] | None = None
    if pdf is not None:
        raw_bytes, name = pdf
    elif url:
        try:
            fetched = await asyncio.to_thread(url_fetch.fetch_public_pdf, url, allow_page_text=True)
        except url_fetch.UrlFetchError as exc:
            return None, _rpc_error(req_id, -32602, str(exc))
        raw_bytes, name = fetched.data, fetched.filename
        extra_meta = {
            "source_url": url,
            "final_url": fetched.final_url,
            "source_page_url": fetched.source_page_url,
            "redirects": fetched.redirects,
        }
        if fetched.from_page_text:
            extra_meta["source_note"] = (
                "The site did not give the PDF to our program, so the text of the web page itself "
                "was analysed. Tables and annexes that are only in the PDF are not covered."
            )
    else:
        return None, _rpc_error(
            req_id,
            -32602,
            "Invalid params: provide a base64 PDF file part, a public https:// URL, "
            "a skill query, or an existing taskId.",
        )
    return await _start_run_from_bytes(
        raw_bytes, name, params, ctx, req_id, started_mono, extra_meta=extra_meta
    )


def _starts_run(params: dict[str, Any]) -> bool:
    if params.get("taskId") or params.get("_refusal") or params.get("_help"):
        return False
    if _extract_pdf_part(params) is not None or _extract_url(params):
        return True
    return not params.get("skill") and not params.get("_latest")


async def _serve(
    method: str, params: dict[str, Any], ctx: SessionCtx, req_id: Any, started_mono: float
) -> tuple[Any, JSONResponse | None]:
    if method == "tasks/get":
        return await asyncio.to_thread(_get_task, params.get("id"), params, ctx, req_id)

    if method == "tasks/list":
        return await asyncio.to_thread(_list_tasks, params), None

    if method == "tasks/cancel":
        denied = _require_role(ctx, "analyst", req_id)
        if denied is not None:
            return None, denied

        def cancel() -> tuple[dict[str, Any] | None, JSONResponse | None]:
            task_id = params.get("id")
            if isinstance(task_id, str) and jobs.load_job(task_id) is not None:
                jobs.request_cancel(task_id, ctx.user.id)
                _record_action(ctx.user, "cancel", "", run_id=task_id)
            return _get_task(task_id, params, ctx, req_id)

        return await asyncio.to_thread(cancel)

    if method == "message/send":
        if _starts_run(params):
            return await _start_run(params, ctx, req_id, started_mono)
        return await asyncio.to_thread(_answer_without_run, params, ctx, req_id, started_mono)

    return None, _rpc_error(req_id, -32601, f"Method not found: {method}")


async def _stream(
    params: dict[str, Any], ctx: SessionCtx, req_id: Any, started_mono: float, v1: bool
) -> AsyncIterator[str]:
    """Server-sent events. A failure becomes an error event, never a broken connection."""
    try:
        async for frame in _stream_frames(params, ctx, req_id, started_mono, v1):
            yield frame
    except Exception:
        log.exception("a2a stream failed")
        yield _sse_error_frame(req_id, -32603, "Internal error. The call failed on our side.")


async def _stream_frames(
    params: dict[str, Any], ctx: SessionCtx, req_id: Any, started_mono: float, v1: bool
) -> AsyncIterator[str]:
    def error(resp: JSONResponse) -> str:
        err = json.loads(resp.body)["error"]
        return _sse_error_frame(req_id, int(err["code"]), str(err["message"]))

    def status(task_id: str | None, state: str, final: bool, text: Any = None, tel: Any = None):
        now, meta = jobs.now_iso(), {"telemetry": tel} if tel is not None else None
        if v1:
            return _sse_frame(
                req_id, a2a_compat.v1_status_update(task_id or "", state, now, text, meta)
            )
        update: dict[str, Any] = {"state": state, "final": final, "timestamp": now}
        if task_id:
            update = {"taskId": task_id, **update}
        if text:
            update["message"] = text
        if meta:
            update["metadata"] = meta
        return _sse_frame(req_id, {"statusUpdate": update})

    def artifact(task_id: str | None, art: dict[str, Any]) -> str:
        if v1:
            return _sse_frame(req_id, a2a_compat.v1_artifact_update(task_id or "", art))
        update: dict[str, Any] = {"artifact": art}
        if task_id:
            update = {"taskId": task_id, **update}
        return _sse_frame(req_id, {"artifactUpdate": update})

    if _starts_run(params):
        result, err_resp = await _start_run(params, ctx, req_id, started_mono)
    else:
        result, err_resp = await asyncio.to_thread(
            _answer_without_run, params, ctx, req_id, started_mono
        )
    if err_resp is not None or result is None:
        yield error(err_resp) if err_resp is not None else _sse_error_frame(req_id, -32603, "error")
        return

    if "id" not in result:  # a direct answer, not a task
        if v1:
            yield _sse_frame(req_id, a2a_compat.to_v1(result, "message/stream"))
            return
        msg, skill = result["message"], params.get("skill") or "help"
        yield status(None, "working", False)
        yield artifact(
            None, {"artifactId": f"skill:{skill}", "name": skill, "parts": msg.get("parts") or []}
        )
        yield status(None, "completed", True, tel=_build_telemetry(started_mono))
        return

    task_id = result["id"]
    state = result["status"]["state"]
    if v1:
        yield _sse_frame(req_id, a2a_compat.to_v1({**result, "artifacts": []}, "message/stream"))
    else:
        yield status(task_id, state, False)

    seq = max((e.get("seq") or 0 for e in result["history"]), default=0)
    started = last_sent = time.monotonic()
    while state not in _TERMINAL_STATES and time.monotonic() - started < STREAM_MAX_S:
        await asyncio.sleep(STREAM_POLL_S)
        job = await asyncio.to_thread(jobs.load_job, task_id)
        if job is None:
            break
        events = await asyncio.to_thread(jobs.read_events, task_id, seq)
        new_state = _STATE_MAP.get(job.get("status", ""), "working")
        if events:
            seq = max(e.get("seq") or 0 for e in events)
        if new_state not in _TERMINAL_STATES and (events or new_state != state):
            yield status(task_id, new_state, False, (events or [{}])[-1].get("message"))
            last_sent = time.monotonic()
        elif time.monotonic() - last_sent > KEEPALIVE_S:
            yield ": still working\n\n"
            last_sent = time.monotonic()
        state = new_state

    done, err_resp = await asyncio.to_thread(_get_task, task_id, params, ctx, req_id)
    if err_resp is not None or done is None:
        yield error(err_resp) if err_resp is not None else _sse_error_frame(req_id, -32603, "error")
        return
    state = done["status"]["state"]
    for art in done["artifacts"]:
        yield artifact(task_id, art)
    text = done["status"].get("message")
    if state not in _TERMINAL_STATES:
        text = "Still running. Ask tasks/get for the result."
    yield status(task_id, state, True, text, done["metadata"].get("telemetry"))
