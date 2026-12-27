# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""Admin-only bank policy management API backed by PolicyStore."""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from src.api import jobs, readmodels, reference, schemas
from src.api.auth import SessionCtx, require
from src.api.config import get_settings
from src.api.sanitize import clean_text
from src.knowledge.policy_store import PolicyEntry, PolicyStore

router = APIRouter(prefix="/api/admin/policies", tags=["policies"])
analysis_router = APIRouter(prefix="/api/analysis", tags=["new analysis"])


def _store() -> PolicyStore:
    return PolicyStore(get_settings().data_dir / "policy_store")


def _parse_meta(pstore: PolicyStore, entry_dict: dict[str, Any]) -> dict[str, Any]:
    sha = entry_dict["sha256"]
    has_parse = pstore.has_cached_parse(sha)
    effective_date: str | None = None
    is_thin_structure = False
    if has_parse:
        try:
            rec, reg = pstore.load_parse(sha)
            if rec.effective_date is not None:
                effective_date = str(rec.effective_date)
            elif rec.issue_date is not None:
                effective_date = str(rec.issue_date)
            pages = rec.page_count or entry_dict.get("page_count") or 0
            levels = {len(c.heading_path) for c in reg.clauses if c.heading_path}
            if pages > 1 and (len(reg.clauses) <= 1 or len(levels) <= 1):
                is_thin_structure = True
        except Exception:
            pass
    if has_parse:
        parse_status = "parsed"
    elif entry_dict.get("error"):
        parse_status = "failed"
    elif pstore.read_events(sha):
        parse_status = "running"
    else:
        parse_status = "pending"
    return {
        "effective_date": effective_date,
        "parse_status": parse_status,
        "is_thin_structure": is_thin_structure,
    }


def _serialize(
    entry_dict: dict[str, Any],
    all_jobs: list[dict[str, Any]],
    pstore: PolicyStore | None = None,
) -> dict[str, Any]:
    used_by = PolicyStore.referencing_runs(entry_dict["sha256"], all_jobs)
    extra = _parse_meta(pstore, entry_dict) if pstore is not None else {}
    return {**entry_dict, "used_by_runs": used_by, **extra}


def describe(entry: PolicyEntry, pstore: PolicyStore | None = None) -> schemas.StoredPolicy:
    store = pstore or _store()
    ocr_pages = None
    already_read = store.has_cached_parse(entry.sha256)
    if already_read:
        record, _ = store.load_parse(entry.sha256)
        ocr_pages = record.ocr_page_count
    return schemas.StoredPolicy(
        sha256=entry.sha256,
        name=clean_text(entry.name),
        version=entry.version,
        status=entry.status,
        uploaded_at=entry.uploaded_at,
        uploaded_by=entry.uploaded_by,
        already_read=already_read,
        pages=entry.page_count,
        pages_needing_ocr=ocr_pages,
        clauses=entry.clause_count,
        error=entry.error,
    )


def find_stored(sha256: str) -> schemas.StoredPolicy | None:
    snap = reference.read_policy_store()
    if snap.error is not None:
        return None
    entry = next((e for e in snap.entries if e.sha256 == sha256), None)
    return describe(entry) if entry is not None else None


def store_for_analysis(pdf: Path, filename: str, user: str) -> str:
    """Keep an uploaded policy so that it is read once. Returns its hash.

    It does not become the bank's active policy: only an admin decides that, on the admin page.
    """
    entry, _ = _store().register_upload(
        pdf.read_bytes(),
        name=Path(filename).stem.replace("_", " "),
        filename=filename,
        uploaded_by=user,
        make_active=False,
    )
    return entry.sha256


def _parse_policy_background(store_root: Path, sha256: str) -> None:
    """Parse, segment clauses, and build persisted HybridIndex in a background thread."""
    pstore = PolicyStore(store_root)
    pdf_path = pstore.pdf_path(sha256)
    pstore.append_event(
        sha256,
        {
            "stage": "preprocess",
            "page": None,
            "status": "running",
            "detail": f"Reading {pdf_path.name} ({sha256[:12]})",
        },
    )
    try:
        from scripts.run_pipeline import _load_embedder_from_config
        from src.contracts.enums import DocType
        from src.knowledge.index import HybridIndex
        from src.knowledge.loader import load_policy

        pol_rec, pol_reg = load_policy(str(pdf_path))
        pstore.append_event(
            sha256,
            {
                "stage": "ocr",
                "page": pol_rec.page_count,
                "status": "done",
                "detail": (
                    f"Parsed {pol_rec.page_count} page(s) into {len(pol_reg.clauses)} clauses"
                ),
            },
        )
        pstore.append_event(
            sha256,
            {
                "stage": "index",
                "page": None,
                "status": "running",
                "detail": f"Building searchable index for {len(pol_reg.clauses)} clauses",
            },
        )
        embedder = _load_embedder_from_config()
        idx = HybridIndex(db_path=pstore.index_path(sha256), embedder=embedder, rebuild=True)
        idx.add(pol_reg, DocType.POLICY)
        pstore.save_parse(
            sha256,
            pol_rec,
            pol_reg,
            embedding_backend=idx.embedding_backend,
        )
        pstore.append_event(
            sha256,
            {
                "stage": "index",
                "page": None,
                "status": "done",
                "detail": f"Stored {len(pol_reg.clauses)} clauses and index ({sha256[:12]})",
            },
        )
        pstore.append_event(
            sha256,
            {
                "stage": "done",
                "page": pol_rec.page_count,
                "status": "done",
                "detail": f"Ready — {len(pol_reg.clauses)} clauses stored",
            },
        )
        if pstore.get(sha256) is None:  # deleted while it was being read
            pstore.remove_files(sha256)
    except Exception as exc:
        if pstore.get(sha256) is None:
            pstore.remove_files(sha256)
            return
        msg = f"{type(exc).__name__}: {exc}"
        pstore.mark_parse_error(sha256, msg)
        pstore.append_event(
            sha256,
            {
                "stage": "error",
                "page": None,
                "status": "error",
                "detail": msg[:300],
            },
        )


@analysis_router.get("/policies", response_model=schemas.StoredPolicies)
def policies_to_choose(_: SessionCtx = Depends(require("analyst"))):
    """The stored policies a new check may be compared with. Withdrawn ones are left out."""
    snap = reference.read_policy_store()
    if snap.error is not None:
        raise HTTPException(status_code=503, detail=snap.error)
    entries = [e for e in snap.entries if e.status != "withdrawn"]
    entries.sort(key=lambda e: (e.status != "active", -e.version))
    return schemas.StoredPolicies(
        items=[describe(e, snap.store) for e in entries],
        all_withdrawn=snap.has_any and not entries,
    )


@analysis_router.get("/plan", response_model=schemas.ComparisonPlan)
def plan(
    policy: str | None = Query(None, max_length=64),
    _: SessionCtx = Depends(require("analyst")),
):
    """Which comparisons would run. ``policy`` is a stored policy's hash, "none", or "upload" for
    one that is staged and will be stored when the check starts."""
    return reference.comparison_plan(policy)


@router.get("")
def list_policies(_: SessionCtx = Depends(require("admin"))) -> dict[str, Any]:
    snap = reference.read_policy_store()
    if snap.error is not None:
        raise HTTPException(status_code=503, detail=snap.error)
    if snap.store is None:
        return {"policies": [], "active_sha256": None, "has_any": False}
    all_jobs = jobs.list_jobs()
    items = [_serialize(e.to_dict(), all_jobs, snap.store) for e in snap.entries]
    return {
        "policies": items,
        "active_sha256": snap.active.sha256 if snap.active else None,
        "has_any": snap.has_any,
    }


@router.post("", status_code=201)
async def upload_policy(
    file: UploadFile = File(...),
    name: str = Form(""),
    ctx: SessionCtx = Depends(require("admin")),
) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) < 100 or not raw.startswith(b"%PDF"):
        raise HTTPException(
            400, detail={"code": "invalid_pdf", "message": "Uploaded file is not a valid PDF."}
        )
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    if len(raw) > max_bytes:
        raise HTTPException(
            413,
            detail={
                "code": "file_too_large",
                "message": f"File exceeds {get_settings().max_upload_mb} MB limit.",
            },
        )

    pstore = _store()
    filename = Path(file.filename or "policy.pdf").name
    entry, is_new = pstore.register_upload(
        raw,
        name=name.strip() or Path(filename).stem.replace("_", " "),
        filename=filename,
        uploaded_by=ctx.user.name or ctx.user.email,
        make_active=True,
    )

    if is_new or not pstore.has_cached_parse(entry.sha256):
        if not is_new:
            pstore.reset_parse_attempt(entry.sha256)
        pstore.append_event(
            entry.sha256,
            {
                "stage": "queued",
                "page": None,
                "status": "queued",
                "detail": f"Uploaded {filename} (v{entry.version}, {entry.short_sha})",
            },
        )
        t = threading.Thread(
            target=_parse_policy_background,
            args=(pstore.root, entry.sha256),
            daemon=True,
        )
        t.start()
        parsing = True
    else:
        parsing = False

    all_jobs = jobs.list_jobs()
    return {
        **_serialize(entry.to_dict(), all_jobs, pstore),
        "is_duplicate": not is_new,
        "parsing": parsing,
    }


@router.get("/{sha256}/events")
async def policy_events(
    sha256: str,
    _: SessionCtx = Depends(require("admin")),
) -> StreamingResponse:
    pstore = _store()
    entry = pstore.get(sha256)
    if entry is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Policy not found."})
    full_sha = entry.sha256

    async def gen():
        sent = 0
        for _ in range(600):
            evs = pstore.read_events(full_sha)
            while sent < len(evs):
                ev = evs[sent]
                sent += 1
                yield f"event: policy\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
                if ev.get("stage") in ("done", "error"):
                    return
            await asyncio.sleep(0.5)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{sha256}/withdraw")
def withdraw_policy(
    sha256: str,
    _: SessionCtx = Depends(require("admin")),
) -> dict[str, Any]:
    pstore = _store()
    entry = pstore.withdraw(sha256)
    if entry is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Policy not found."})
    return _serialize(entry.to_dict(), jobs.list_jobs(), pstore)


@router.delete("/{sha256}")
def delete_policy(
    sha256: str,
    ctx: SessionCtx = Depends(require("admin")),
) -> dict[str, Any]:
    pstore = _store()
    entry = pstore.get(sha256)
    if entry is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Policy not found."})
    used_by = PolicyStore.referencing_runs(entry.sha256, jobs.list_jobs())
    if used_by:
        raise HTTPException(
            409,
            detail={
                "code": "policy_in_use",
                "message": (
                    "Cannot delete a policy that past runs compared against. "
                    "Mark it withdrawn instead to preserve the audit trail."
                ),
                "used_by_runs": used_by,
            },
        )
    # The record of the deletion is written first: if it cannot be, nothing is removed.
    readmodels.actions_log().append(
        {
            "ts": jobs.now_iso(),
            "user_id": ctx.user.id,
            "user_name": ctx.user.name,
            "action": "policy_deleted",
            "detail": f"{entry.name} v{entry.version} ({entry.sha256})"[:500],
            "run_id": None,
        }
    )
    pstore.delete(entry.sha256)
    return {"deleted": True, "sha256": entry.sha256, "name": entry.name}


@router.get("/{sha256}/detail")
def policy_detail(
    sha256: str,
    _: SessionCtx = Depends(require("admin")),
) -> dict[str, Any]:
    pstore = _store()
    entry = pstore.get(sha256)
    if entry is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Policy not found."})
    all_jobs = jobs.list_jobs()
    policy_out = _serialize(entry.to_dict(), all_jobs, pstore)
    events = pstore.read_events(entry.sha256)

    clauses_out: list[dict[str, Any]] = []
    if pstore.has_cached_parse(entry.sha256):
        _, reg = pstore.load_parse(entry.sha256)
        for c in reg.clauses:
            clauses_out.append(
                {
                    "clause_id": c.clause_id,
                    "heading_path": list(c.heading_path),
                    "heading": c.heading_path[-1] if c.heading_path else c.clause_id,
                    "text": c.text,
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                    "char_start": c.char_start,
                    "char_end": c.char_end,
                    "requires_review": c.requires_review,
                    "review_reasons": list(c.review_reasons),
                }
            )

    jobs_by_id = {j.get("run_id"): j for j in all_jobs}
    used_runs: list[dict[str, Any]] = []
    matches: list[dict[str, Any]] = []
    matched_ids: set[str] = set()
    for rid in policy_out.get("used_by_runs") or []:
        job = jobs_by_id.get(rid) or {}
        run_name = job.get("display_name") or rid
        used_runs.append(
            {
                "run_id": rid,
                "display_name": run_name,
                "status": job.get("status"),
                "created_at": job.get("created_at"),
            }
        )
        art = readmodels.load_artifact(rid)
        if not art:
            continue
        for f in art.get("findings") or []:
            diff = f.get("diff") or {}
            cvp_status = diff.get("circular_vs_policy_status") or "not_recorded"
            cvp_diffs = diff.get("circular_vs_policy") or []
            diff_count = len(cvp_diffs) if isinstance(cvp_diffs, list) else int(cvp_diffs or 0)
            ob = f.get("obligation") or {}
            ob_id = f.get("obligation_id") or ob.get("obligation_id") or f.get("finding_id") or ""
            raw_title = (
                f.get("subject")
                or ob.get("subject")
                or f.get("quote")
                or ob.get("quote")
                or ob_id
            )
            ob_title = clean_text(str(raw_title))[:160]

            cids: list[str] = []
            if f.get("policy_clause_id"):
                cids.append(str(f["policy_clause_id"]))
            for ci in f.get("change_intents") or []:
                tgt = ci.get("target") or {}
                if tgt.get("kind") == "policy" and tgt.get("id"):
                    cids.append(str(tgt["id"]))
            rr = f.get("rule_resolution") or {}
            if rr.get("linked_policy_clause"):
                cids.append(str(rr["linked_policy_clause"]))

            verdict = (
                "aligned"
                if cvp_status == "compared" and diff_count == 0
                else "divergent"
                if cvp_status == "compared" and diff_count > 0
                else str(cvp_status)
            )
            for cid in dict.fromkeys(cids):
                if cid == "unmatched-policy":
                    continue
                matched_ids.add(cid)
                matches.append(
                    {
                        "clause_id": cid,
                        "run_id": rid,
                        "run_name": run_name,
                        "finding_id": f.get("finding_id") or ob_id,
                        "obligation_id": ob_id,
                        "obligation_title": ob_title,
                        "verdict": verdict,
                        "diff_count": diff_count,
                    }
                )

    unmatched_ids = [c["clause_id"] for c in clauses_out if c["clause_id"] not in matched_ids]
    return {
        "policy": policy_out,
        "clauses": clauses_out,
        "events": events,
        "analysis": {
            "runs": used_runs,
            "matches": matches,
            "unmatched_clause_ids": unmatched_ids,
        },
    }
