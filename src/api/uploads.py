"""Upload validation and staging.

Validation reuses the backend's own ``ingestion.validate.validate_pdf`` (magic bytes, minimum size)
and ``docintel.router.measure`` / ``route`` for digital-vs-scanned page counts. No new reading or
classification logic lives here.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pymupdf

from src.api.config import get_settings
from src.api.storage import data_path, read_json, write_json_atomic
from src.contracts.errors import DocIntelError
from src.ingestion.validate import validate_pdf

log = logging.getLogger("api.uploads")
# Page classification runs in a separate process: on large PDFs it is CPU-bound Python and, in a
# thread, would hold the GIL and delay live event streams for every user.
_POOL: ProcessPoolExecutor | None = None


def _pool() -> ProcessPoolExecutor:
    global _POOL
    if _POOL is None:
        _POOL = ProcessPoolExecutor(max_workers=2)
    return _POOL


def _warm() -> None:
    from src.docintel.router import route  # noqa: F401, PLC0415
    from src.docintel.signals import measure  # noqa: F401, PLC0415


def warm_pool() -> None:
    """Spawn the classifier process at startup (fire and forget).

    On Windows a cold spawn re-imports the API in the child; doing that at startup keeps the
    first upload from waiting ~30 s with nothing on screen.
    """
    try:
        _pool().submit(_warm)
    except Exception as exc:  # noqa: BLE001 - classification still works, just cold
        log.warning("classifier warm-up skipped: %s", type(exc).__name__)


_TOKEN_TTL_S = 3600


class UploadRejected(Exception):
    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _dir(token: str) -> Path:
    if not token.startswith("u-") or not all(c in "0123456789abcdef" for c in token[2:]):
        raise UploadRejected(
            "bad_token", "This upload is no longer available. Please add the file again.", 404
        )
    return data_path("uploads", token)


def inspect_and_stage(body: bytes, filename: str, user_id: str) -> dict[str, Any]:
    s = get_settings()
    if len(body) == 0:
        raise UploadRejected("empty", "The file is empty (0 bytes).")
    if len(body) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected("too_large", f"The file is larger than {s.max_upload_mb} MB.", 413)
    try:
        validate_pdf(body, content_type=None, min_bytes=s.min_upload_bytes)
    except DocIntelError as exc:
        if "magic" in str(exc):
            raise UploadRejected(
                "not_pdf", "This is not a PDF file. Please upload the circular as a PDF."
            ) from exc
        raise UploadRejected("too_small", "The file is too small to be a real PDF.") from exc
    try:
        doc = pymupdf.open(stream=body, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise UploadRejected("corrupt", "The PDF is damaged and cannot be opened.") from exc
    try:
        if doc.needs_pass or doc.is_encrypted:
            raise UploadRejected(
                "encrypted",
                "The PDF is password-protected. Please upload a copy without a password.",
            )
        pages = doc.page_count
        if pages == 0:
            raise UploadRejected("no_pages", "The PDF has no pages.")
        if pages > s.max_pages:
            raise UploadRejected(
                "too_many_pages", f"The PDF has {pages} pages; the limit is {s.max_pages}."
            )
        try:
            doc.load_page(0).get_text()
        except Exception as exc:  # noqa: BLE001
            raise UploadRejected("corrupt", "The PDF is damaged and cannot be read.") from exc
    finally:
        doc.close()

    sha = hashlib.sha256(body).hexdigest()
    token = "u-" + secrets.token_hex(12)
    d = data_path("uploads", token)
    d.mkdir(parents=True, exist_ok=True)
    (d / "file.pdf").write_bytes(body)
    meta = {
        "token": token,
        "display_name": filename[:200] or "circular.pdf",
        "size_bytes": len(body),
        "sha256": sha,
        "pages": pages,
        "classified": 0,
        "counts": {"digital": 0, "scanned": 0, "mixed": 0, "empty": 0},
        "classify_done": False,
        "classify_error": None,
        "user_id": user_id,
        "created": time.time(),
    }
    write_json_atomic(d / "meta.json", meta)
    _pool().submit(_classify, token, str(get_settings().data_dir))
    _cleanup_old()
    return meta


def _classify(token: str, data_dir: str | None = None) -> None:
    if data_dir:  # child process: same data dir as the API that staged the upload
        import os

        os.environ["API_DATA_DIR"] = data_dir
        get_settings.cache_clear()
    from src.docintel.router import route
    from src.docintel.signals import measure

    d = data_path("uploads", token)
    meta = read_json(d / "meta.json")
    if not meta:
        return
    try:
        doc = pymupdf.open(d / "file.pdf")
        try:
            for page in doc:
                sig = measure(page)
                dec = route(sig, page)
                bucket = dec.bucket.value
                key = {
                    "text_only": "digital",
                    "ocr_needed": "scanned",
                    "hybrid": "mixed",
                    "empty": "empty",
                }.get(bucket, "mixed")
                meta["counts"][key] += 1
                meta["classified"] += 1
                # Per page for short files so progress is visible; every 5 pages for long ones.
                step = 1 if meta["pages"] <= 50 else 5
                if meta["classified"] % step == 0 or meta["classified"] == meta["pages"]:
                    write_json_atomic(d / "meta.json", meta)
        finally:
            doc.close()
        meta["classify_done"] = True
    except Exception as exc:  # noqa: BLE001
        meta["classify_error"] = "Page types could not be determined before the check."
        log.warning("classification failed: %s", type(exc).__name__)
    write_json_atomic(d / "meta.json", meta)


def staged_file(token: str) -> Path:
    return _dir(token) / "file.pdf"


def get_staged(token: str, user_id: str) -> dict[str, Any]:
    meta = read_json(_dir(token) / "meta.json")
    if not meta or meta.get("user_id") != user_id:
        raise UploadRejected(
            "bad_token", "This upload is no longer available. Please add the file again.", 404
        )
    return meta


def consume_staged(token: str, user_id: str, dest: Path) -> dict[str, Any]:
    meta = get_staged(token, user_id)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_dir(token) / "file.pdf", dest)
    return meta


def _cleanup_old() -> None:
    root = data_path("uploads")
    if not root.is_dir():
        return
    cutoff = time.time() - _TOKEN_TTL_S
    for d in root.iterdir():
        meta = read_json(d / "meta.json") or {}
        if meta.get("created", 0) < cutoff:
            shutil.rmtree(d, ignore_errors=True)
