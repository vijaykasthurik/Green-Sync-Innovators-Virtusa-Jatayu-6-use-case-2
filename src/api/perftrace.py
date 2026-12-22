"""Opt-in request timing for performance work (``PERF_TRACE=1``; off by default).

Per request it appends one JSON line to ``<data_dir>/perf_trace.jsonl`` with: path, status,
total ms, response bytes as sent (after gzip, when the client accepts it), and time spent in
  io_ms     - file reads / JSON parsing / audit-db reads done by the adapter,
  audit_ms  - hash-chain verification (C6 audit db and the adapter's chained logs),
  ser_ms    - FastAPI response-model validation + serialisation.
Buckets are exclusive: time inside a nested bucketed call counts once, for the outermost bucket.

Read-only wrappers around existing functions; when PERF_TRACE is unset nothing is patched and
nothing is written.
"""

from __future__ import annotations

import contextvars
import functools
import json
import os
import threading
import time
from collections.abc import Callable
from typing import Any

_ctx: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar("perf", default=None)
_write_lock = threading.Lock()


def enabled() -> bool:
    return os.environ.get("PERF_TRACE", "").strip().lower() in ("1", "true", "yes")


def _timed(bucket: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def wrapper(*a: Any, **kw: Any) -> Any:
        st = _ctx.get()
        if st is None or st["depth"]:
            if st is not None:
                st["depth"] += 1
                try:
                    return fn(*a, **kw)
                finally:
                    st["depth"] -= 1
            return fn(*a, **kw)
        st["depth"] = 1
        t0 = time.perf_counter()
        try:
            return fn(*a, **kw)
        finally:
            st[bucket] += (time.perf_counter() - t0) * 1000
            st["depth"] = 0

    return wrapper


def _timed_async(bucket: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    async def wrapper(*a: Any, **kw: Any) -> Any:
        st = _ctx.get()
        t0 = time.perf_counter()
        try:
            return await fn(*a, **kw)
        finally:
            if st is not None:
                st[bucket] += (time.perf_counter() - t0) * 1000

    return wrapper


def install(app: Any, out_path: Any) -> None:
    """Patch read helpers with timers and add the logging middleware."""
    import fastapi.routing as fr

    from src.api import audit_reader, readmodels, storage, studio

    import sys

    orig = storage.read_json
    storage.read_json = _timed("io_ms", orig)
    for name, mod in list(sys.modules.items()):
        if name.startswith("src.api.") and getattr(mod, "read_json", None) is orig:
            mod.read_json = storage.read_json
    storage.ChainedLog.iter_raw = _timed("io_ms", storage.ChainedLog.iter_raw)
    storage.ChainedLog.verify = _timed("audit_ms", storage.ChainedLog.verify)
    audit_reader.read_events = _timed("io_ms", audit_reader.read_events)
    audit_reader.verify = _timed("audit_ms", audit_reader.verify)
    readmodels.load_artifact = _timed("io_ms", readmodels.load_artifact)
    readmodels.load_audit = _timed("io_ms", readmodels.load_audit)
    studio._store = _timed("io_ms", studio._store)
    fr.serialize_response = _timed_async("ser_ms", fr.serialize_response)

    @app.middleware("http")
    async def perf_trace(request: Any, call_next: Any) -> Any:
        st = {"io_ms": 0.0, "audit_ms": 0.0, "ser_ms": 0.0, "depth": 0}
        token = _ctx.set(st)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            _ctx.reset(token)
        size = response.headers.get("content-length")
        rec = {
            "ts": time.time(),
            "method": request.method,
            "path": request.url.path,
            "query": request.url.query,
            "status": response.status_code,
            "total_ms": round((time.perf_counter() - t0) * 1000, 2),
            "bytes": int(size) if size is not None else None,
            "io_ms": round(st["io_ms"], 2),
            "audit_ms": round(st["audit_ms"], 2),
            "ser_ms": round(st["ser_ms"], 2),
        }
        with _write_lock, open(out_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        return response
