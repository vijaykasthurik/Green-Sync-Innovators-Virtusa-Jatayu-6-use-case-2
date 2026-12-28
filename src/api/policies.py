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

from src.api import jobs, reference, schemas
from src.api.auth import SessionCtx, require
from src.api.config import get_settings
from src.api.sanitize import clean_text
from src.knowledge.policy_store import PolicyEntry, PolicyStore

router = APIRouter(prefix="/api/admin/policies", tags=["policies"])
analysis_router = APIRouter(prefix="/api/analysis", tags=["new analysis"])


def _store() -> PolicyStore:
    return PolicyStore(get_settings().data_dir / "policy_store")


def _already_read(pstore: PolicyStore, sha: str) -> bool:
    """Read on this machine, or read elsewhere and kept in the shared database."""
    return pstore.has_cached_parse(sha) or pstore.has_pg_parse(sha)


def _nothing_stored() -> bool:
    """No local policy file and no shared database. Looking must not create a store."""
    from src.db.stores.factory import get_stores

    root = get_settings().data_dir / "policy_store"
    return get_stores().backend != "postgres" and not (root / "policies.sqlite3").is_file()


def _serialize(entry_dict: dict[str, Any], all_jobs: list[dict[str, Any]]) -> dict[str, Any]:
    used_by = PolicyStore.referencing_runs(entry_dict["sha256"], all_jobs)
    return {**entry_dict, "used_by_runs": used_by}


def describe(entry: PolicyEntry) -> schemas.StoredPolicy:
    pstore = _store()
    ocr_pages = None
    already_read = _already_read(pstore, entry.sha256)
    if already_read:
        record, _ = pstore.load_parse(entry.sha256)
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
    if _nothing_stored():
        return None
    entry = _store().get(sha256)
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
                "stage": "forms",
                "page": None,
                "status": "running",
                "detail": f"Precomputing policy forms for {len(pol_reg.clauses)} clauses",
            },
        )
        from scripts.precompute_policy_forms import precompute_one_policy

        form_res = precompute_one_policy(pstore, sha256)
        pstore.append_event(
            sha256,
            {
                "stage": "forms",
                "page": None,
                "status": "done",
                "detail": (
                    f"Precomputed {form_res['new_forms']} forms, "
                    f"{form_res['new_empty']} empty, {len(form_res['failed'])} failed"
                ),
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
    except Exception as exc:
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
    if _nothing_stored():
        return schemas.StoredPolicies(items=[])
    entries = [e for e in _store().list_policies() if e.status != "withdrawn"]
    entries.sort(key=lambda e: (e.status != "active", -e.version))
    return schemas.StoredPolicies(items=[describe(e) for e in entries])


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
    pstore = _store()
    all_jobs = jobs.list_jobs()
    items = [_serialize(e.to_dict(), all_jobs) for e in pstore.list_policies()]
    active = pstore.get_active()
    return {
        "policies": items,
        "active_sha256": active.sha256 if active else None,
        "has_any": pstore.has_any(),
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

    if is_new or not _already_read(pstore, entry.sha256):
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
        **_serialize(entry.to_dict(), all_jobs),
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
    return _serialize(entry.to_dict(), jobs.list_jobs())


@router.delete("/{sha256}")
def delete_policy(
    sha256: str,
    _: SessionCtx = Depends(require("admin")),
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
    # Per ADR 0006: never hard-delete stored policy bytes/clauses; mark withdrawn.
    updated = pstore.withdraw(entry.sha256)
    assert updated is not None
    return _serialize(updated.to_dict(), jobs.list_jobs())
