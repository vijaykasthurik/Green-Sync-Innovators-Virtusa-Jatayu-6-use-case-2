"""File helpers: atomic JSON, append-only hash-chained JSONL, per-run directory layout."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from src.api.config import get_settings

RUN_ID_RE = re.compile(r"^r-[0-9a-f]{16}$")
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        lk = _locks.get(key)
        if lk is None:
            lk = _locks[key] = threading.Lock()
        return lk


def write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, default=str)
        for attempt in range(20):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:  # Windows: reader holds the file for a moment
                if attempt == 19:
                    raise
                threading.Event().wait(0.05)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_json(path: Path, default: Any = None) -> Any:
    for _ in range(5):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return default
        except (json.JSONDecodeError, PermissionError):
            threading.Event().wait(0.05)
    return default


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class ChainedLog:
    """Append-only JSONL where each line carries ``prev_hash`` and ``hash`` (SHA-256)."""

    GENESIS = "GENESIS"

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = lock_for(f"chain:{path}")

    def _last_hash(self) -> str:
        last = self.GENESIS
        for rec in self.iter_raw():
            last = rec.get("hash", last)
        return last

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            prev = self._last_hash()
            body = {**record, "prev_hash": prev}
            body["hash"] = hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(body, default=str) + "\n")
            return body

    def iter_raw(self) -> Iterator[dict[str, Any]]:
        if not self.path.exists():
            return
        with self.path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, index of first broken line)."""
        prev = self.GENESIS
        for idx, rec in enumerate(self.iter_raw()):
            h = rec.get("hash")
            body = {k: v for k, v in rec.items() if k != "hash"}
            if rec.get("prev_hash") != prev:
                return False, idx
            if hashlib.sha256(_canon(body).encode("utf-8")).hexdigest() != h:
                return False, idx
            prev = h
        return True, None


class RunPaths:
    def __init__(self, run_id: str) -> None:
        if not RUN_ID_RE.match(run_id):
            raise ValueError("bad run id")
        self.run_id = run_id
        self.root = get_settings().runs_dir / run_id

    @property
    def job(self) -> Path:
        return self.root / "job.json"

    @property
    def upload(self) -> Path:
        return self.root / "upload.pdf"

    @property
    def backend(self) -> Path:
        return self.root / "backend"

    @property
    def artifact(self) -> Path:
        return self.root / "artifact.json"

    @property
    def result(self) -> Path:
        return self.root / "result.json"

    @property
    def heartbeat(self) -> Path:
        return self.root / "heartbeat"

    @property
    def worker_log(self) -> Path:
        return self.root / "worker.log"

    @property
    def events(self) -> Path:
        return self.root / "events.jsonl"

    def audit_db(self) -> Path | None:
        d = self.backend / "audit"
        if not d.is_dir():
            return None
        dbs = sorted(d.glob("*.db"))
        return dbs[0] if dbs else None

    def run_store_file(self) -> Path | None:
        d = self.backend / "runs"
        if not d.is_dir():
            return None
        files = sorted(p for p in d.glob("run-*.json"))
        return files[0] if files else None


def data_path(*parts: str) -> Path:
    return get_settings().data_dir.joinpath(*parts)


def _storage_roots(audit_db_path: str | None) -> list[Path]:
    from src.api.config import REPO_ROOT

    roots: list[Path] = []
    if audit_db_path:
        raw = Path(audit_db_path)
        db_file = raw if raw.is_absolute() else (REPO_ROOT / raw)
        roots.append(db_file.parent.parent)
    roots.append(REPO_ROOT / "storage")
    return roots


def resolve_audit_db(run_id: str, *, audit_db_path: str | None = None) -> Path | None:
    """Locate the run's SQLite audit DB (per-run backend first, fallback only in Postgres)."""
    db = RunPaths(run_id).audit_db()
    if db is not None:
        return db
    from src.db.connection import is_postgres

    if not is_postgres() or not audit_db_path:
        return None
    from src.api.config import REPO_ROOT

    raw = Path(audit_db_path)
    candidate = raw if raw.is_absolute() else (REPO_ROOT / raw)
    return candidate if candidate.is_file() else None


def resolve_run_store_file(
    run_id: str,
    *,
    trace_id: str | None = None,
    audit_db_path: str | None = None,
) -> Path | None:
    """Locate the run's RunStore JSON (per-run backend first, shared fallback in Postgres)."""
    direct = RunPaths(run_id).run_store_file()
    if direct is not None:
        return direct
    from src.db.connection import is_postgres

    if not is_postgres() or not trace_id:
        return None
    for root in _storage_roots(audit_db_path):
        candidate = root / "runs" / f"{trace_id}.json"
        if candidate.is_file():
            return candidate
    return None
