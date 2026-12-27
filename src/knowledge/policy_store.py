"""Content-hashed bank policy store and parse/index/form cache.

Every uploaded policy PDF is stored in an immutable directory keyed by its full
SHA-256 content hash:

    <store_dir>/
      policies.sqlite3          metadata + version history (active/superseded/withdrawn)
      <sha256>/
        policy.pdf              exact original PDF bytes
        record.json             parsed DocumentRecord
        clauses.json            parsed ClauseRegistry (with character offsets + fragments)
        index.sqlite3           persisted HybridIndex (FTS5 + embeddings)
        forms.json              cached A1 NormalisedForm dict keyed by clause_id
        events.jsonl            real parse/index progress events for SSE streaming

Policies are never overwritten or hard-deleted once stored. Uploading a new PDF
creates the next version and marks the previous active version ``superseded``.
Withdrawing marks ``status = "withdrawn"`` while keeping all evidence intact.
"""

from __future__ import annotations

import gc
import hashlib
import json
import re
import shutil
import sqlite3
import threading
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.checks.c5_diff import NormalisedForm
from src.contracts.clause import ClauseRegistry
from src.contracts.document import DocumentRecord


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass(frozen=True)
class PolicyEntry:
    sha256: str
    short_sha: str
    name: str
    filename: str
    version: int
    status: str  # "active" | "superseded" | "withdrawn"
    uploaded_at: str
    uploaded_by: str
    page_count: int | None = None
    clause_count: int | None = None
    parsed_at: str | None = None
    embedding_backend: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PolicyStore:
    """SQLite + filesystem content-addressed store for bank policies."""

    def __init__(self, store_dir: str | Path) -> None:
        self.root = Path(store_dir)
        self.db_path = self.root / "policies.sqlite3"
        self._lock = threading.Lock()
        if self._pg() is None:
            self.root.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS policies (
                    sha256 TEXT PRIMARY KEY,
                    short_sha TEXT NOT NULL,
                    name TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    uploaded_at TEXT NOT NULL,
                    uploaded_by TEXT NOT NULL,
                    page_count INTEGER,
                    clause_count INTEGER,
                    parsed_at TEXT,
                    embedding_backend TEXT,
                    error TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_policies_status ON policies(status);
                CREATE INDEX IF NOT EXISTS idx_policies_version ON policies(version DESC);
                """
            )
            con.commit()

    def policy_dir(self, sha256: str) -> Path:
        return self.root / sha256

    def pdf_path(self, sha256: str) -> Path:
        return self.policy_dir(sha256) / "policy.pdf"

    def record_path(self, sha256: str) -> Path:
        return self.policy_dir(sha256) / "record.json"

    def clauses_path(self, sha256: str) -> Path:
        return self.policy_dir(sha256) / "clauses.json"

    def index_path(self, sha256: str, embedding_backend: str | None = None) -> Path:
        if not embedding_backend:
            return self.policy_dir(sha256) / "index.sqlite3"
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", embedding_backend.strip()).strip("-")
        return self.policy_dir(sha256) / f"index.{slug}.sqlite3"

    def forms_path(self, sha256: str) -> Path:
        return self.policy_dir(sha256) / "forms.json"

    def events_path(self, sha256: str) -> Path:
        return self.policy_dir(sha256) / "events.jsonl"

    @staticmethod
    def _row_to_entry(row: sqlite3.Row) -> PolicyEntry:
        return PolicyEntry(
            sha256=str(row["sha256"]),
            short_sha=str(row["short_sha"]),
            name=str(row["name"]),
            filename=str(row["filename"]),
            version=int(row["version"]),
            status=str(row["status"]),
            uploaded_at=str(row["uploaded_at"]),
            uploaded_by=str(row["uploaded_by"]),
            page_count=int(row["page_count"]) if row["page_count"] is not None else None,
            clause_count=int(row["clause_count"]) if row["clause_count"] is not None else None,
            parsed_at=str(row["parsed_at"]) if row["parsed_at"] is not None else None,
            embedding_backend=(
                str(row["embedding_backend"]) if row["embedding_backend"] is not None else None
            ),
            error=str(row["error"]) if row["error"] is not None else None,
        )

    @staticmethod
    def _pg() -> Any | None:
        from src.db.stores.factory import get_stores

        stores = get_stores()
        if stores.backend == "postgres" and stores.policies is not None:
            return stores.policies
        return None

    @staticmethod
    def _dict_to_entry(d: dict[str, Any]) -> PolicyEntry:
        return PolicyEntry(
            sha256=str(d["sha256"]),
            short_sha=str(d["short_sha"]),
            name=str(d["name"]),
            filename=str(d["filename"]),
            version=int(d["version"]),
            status=str(d["status"]),
            uploaded_at=str(d["uploaded_at"]),
            uploaded_by=str(d["uploaded_by"]),
            page_count=int(d["page_count"]) if d.get("page_count") is not None else None,
            clause_count=int(d["clause_count"]) if d.get("clause_count") is not None else None,
            parsed_at=str(d["parsed_at"]) if d.get("parsed_at") is not None else None,
            embedding_backend=(
                str(d["embedding_backend"]) if d.get("embedding_backend") is not None else None
            ),
            error=str(d["error"]) if d.get("error") is not None else None,
        )

    def has_any(self) -> bool:
        pg = self._pg()
        if pg is not None:
            return bool(pg.has_any())
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM policies LIMIT 1").fetchone()
            return row is not None

    def get(self, sha256: str) -> PolicyEntry | None:
        pg = self._pg()
        if pg is not None:
            d = pg.get(sha256)
            return self._dict_to_entry(d) if d is not None else None
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM policies WHERE sha256 = ? OR short_sha = ? LIMIT 1",
                (sha256, sha256),
            ).fetchone()
            return self._row_to_entry(row) if row is not None else None

    def get_active(self) -> PolicyEntry | None:
        pg = self._pg()
        if pg is not None:
            d = pg.get_active()
            return self._dict_to_entry(d) if d is not None else None
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM policies WHERE status = 'active' ORDER BY version DESC LIMIT 1"
            ).fetchone()
            return self._row_to_entry(row) if row is not None else None

    def list_policies(self) -> list[PolicyEntry]:
        pg = self._pg()
        if pg is not None:
            return [self._dict_to_entry(d) for d in pg.list_policies()]
        with self._connect() as con:
            rows = con.execute("SELECT * FROM policies ORDER BY version DESC").fetchall()
            return [self._row_to_entry(r) for r in rows]

    def register_upload(
        self,
        pdf_bytes: bytes,
        *,
        name: str,
        filename: str,
        uploaded_by: str,
        make_active: bool = True,
    ) -> tuple[PolicyEntry, bool]:
        """Store PDF bytes keyed by SHA-256. Returns (entry, is_new)."""
        digest = sha256_bytes(pdf_bytes)
        pdir = self.policy_dir(digest)
        pdir.mkdir(parents=True, exist_ok=True)
        pdf_dest = self.pdf_path(digest)
        if not pdf_dest.is_file():
            pdf_dest.write_bytes(pdf_bytes)

        pg = self._pg()
        if pg is not None:
            d, is_new = pg.register(
                sha256=digest,
                name=name,
                filename=filename,
                uploaded_by=uploaded_by,
                make_active=make_active,
            )
            return self._dict_to_entry(d), is_new

        with self._lock, self._connect() as con:
            existing = con.execute(
                "SELECT * FROM policies WHERE sha256 = ?", (digest,)
            ).fetchone()
            if existing is not None:
                entry = self._row_to_entry(existing)
                if make_active and entry.status != "active":
                    con.execute(
                        "UPDATE policies SET status = 'active' WHERE sha256 = ?", (digest,)
                    )
                    con.commit()
                    row = con.execute(
                        "SELECT * FROM policies WHERE sha256 = ?", (digest,)
                    ).fetchone()
                    return self._row_to_entry(row), False
                return entry, False

            max_ver = con.execute("SELECT COALESCE(MAX(version), 0) FROM policies").fetchone()[0]
            version = int(max_ver) + 1
            status = "active" if make_active else "superseded"
            con.execute(
                """
                INSERT INTO policies
                (sha256, short_sha, name, filename, version, status, uploaded_at, uploaded_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    digest,
                    digest[:12],
                    name.strip() or filename,
                    filename,
                    version,
                    status,
                    _now_iso(),
                    uploaded_by,
                ),
            )
            con.commit()
            row = con.execute("SELECT * FROM policies WHERE sha256 = ?", (digest,)).fetchone()
            return self._row_to_entry(row), True

    def register_local_file(
        self,
        pdf_path: str | Path,
        *,
        name: str | None = None,
        uploaded_by: str = "pipeline",
        make_active: bool = False,
    ) -> tuple[PolicyEntry, bool]:
        p = Path(pdf_path)
        return self.register_upload(
            p.read_bytes(),
            name=name or p.stem.replace("_", " ").upper(),
            filename=p.name,
            uploaded_by=uploaded_by,
            make_active=make_active,
        )

    def has_cached_parse(self, sha256: str) -> bool:
        return (
            self.record_path(sha256).is_file()
            and self.clauses_path(sha256).is_file()
            and self.index_path(sha256).is_file()
        )

    def has_pg_parse(self, sha256: str) -> bool:
        pg = self._pg()
        return bool(pg.has_parse(sha256)) if pg is not None else False

    def save_parse(
        self,
        sha256: str,
        record: DocumentRecord,
        registry: ClauseRegistry,
        *,
        embedding_backend: str | None = None,
    ) -> None:
        rec_json = record.model_dump_json(indent=2)
        reg_json = registry.model_dump_json(indent=2)
        pdir = self.policy_dir(sha256)
        pdir.mkdir(parents=True, exist_ok=True)
        self.record_path(sha256).write_text(rec_json, encoding="utf-8")
        self.clauses_path(sha256).write_text(reg_json, encoding="utf-8")
        pg = self._pg()
        if pg is not None:
            pg.save_parse(
                sha256,
                page_count=record.page_count,
                clause_count=len(registry.clauses),
                record_json=rec_json,
                clauses_json=reg_json,
                embedding_backend=embedding_backend,
            )
            return
        with self._lock, self._connect() as con:
            con.execute(
                """
                UPDATE policies
                SET page_count = ?, clause_count = ?, parsed_at = ?,
                    embedding_backend = ?, error = NULL,
                    status = CASE WHEN status = 'withdrawn' THEN status ELSE 'active' END
                WHERE sha256 = ?
                """,
                (
                    record.page_count,
                    len(registry.clauses),
                    _now_iso(),
                    embedding_backend,
                    sha256,
                ),
            )
            con.commit()

    def mark_parse_error(self, sha256: str, error: str) -> None:
        pg = self._pg()
        if pg is not None:
            pg.mark_parse_error(sha256, error)
            return
        with self._lock, self._connect() as con:
            con.execute(
                "UPDATE policies SET error = ? WHERE sha256 = ?",
                (error[:500], sha256),
            )
            con.commit()

    def load_parse(self, sha256: str) -> tuple[DocumentRecord, ClauseRegistry]:
        pg = self._pg()
        if pg is not None:
            cached = pg.load_parse(sha256)
            if cached is not None:
                rec_d, reg_d = cached
                return (
                    DocumentRecord.model_validate(rec_d),
                    ClauseRegistry.model_validate(reg_d),
                )
        rec = DocumentRecord.model_validate_json(
            self.record_path(sha256).read_text(encoding="utf-8")
        )
        reg = ClauseRegistry.model_validate_json(
            self.clauses_path(sha256).read_text(encoding="utf-8")
        )
        return rec, reg

    def _load_forms_raw(self, sha256: str) -> dict[str, Any]:
        pg = self._pg()
        if pg is not None:
            raw_pg = pg.load_forms(sha256)
            if raw_pg is not None:
                return dict(raw_pg)
        fp = self.forms_path(sha256)
        if not fp.is_file():
            return {}
        return dict(json.loads(fp.read_text(encoding="utf-8")))

    @staticmethod
    def segmenter_version() -> str:
        """Hash of src/docintel/segment.py so segmentation changes invalidate cached parses."""
        seg_path = Path(__file__).resolve().parents[1] / "docintel" / "segment.py"
        if seg_path.is_file():
            return sha256_file(seg_path)[:12]
        return "unknown"

    def parse_cache_key(self, sha256: str, *, embedding_backend: str | None = None) -> str:
        """Composite cache key: policy SHA + segmenter version + embedding backend."""
        seg_v = self.segmenter_version()
        eb = embedding_backend or "default"
        return f"{sha256}:seg={seg_v}:emb={eb}"

    def _save_forms_raw(self, sha256: str, payload: dict[str, Any]) -> None:
        pg = self._pg()
        if pg is not None:
            pg.save_forms(sha256, payload)
            return
        pdir = self.policy_dir(sha256)
        pdir.mkdir(parents=True, exist_ok=True)
        self.forms_path(sha256).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def load_cached_forms(self, sha256: str) -> dict[str, NormalisedForm]:
        raw = self._load_forms_raw(sha256)
        out: dict[str, NormalisedForm] = {}
        for cid, data in raw.items():
            if cid.startswith("__") or data is None:
                continue
            out[cid] = NormalisedForm.model_validate(data)
        return out

    def load_cached_empty_keys(self, sha256: str) -> set[str]:
        raw = self._load_forms_raw(sha256)
        vals = raw.get("__empty_clause_keys__")
        if isinstance(vals, list):
            return {str(v) for v in vals}
        return set()

    def save_cached_forms(
        self,
        sha256: str,
        forms: dict[str, NormalisedForm],
        *,
        empty_keys: set[str] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            cid: form.model_dump(mode="json") for cid, form in forms.items()
        }
        existing_empty = self.load_cached_empty_keys(sha256) if empty_keys is not None else set()
        merged_empty = sorted(existing_empty | (empty_keys or set()))
        if merged_empty:
            payload["__empty_clause_keys__"] = merged_empty
        self._save_forms_raw(sha256, payload)

    def append_event(self, sha256: str, event: dict[str, Any]) -> None:
        pdir = self.policy_dir(sha256)
        pdir.mkdir(parents=True, exist_ok=True)
        ev_file = self.events_path(sha256)
        line = json.dumps({"ts": _now_iso(), **event}, ensure_ascii=False)
        with self._lock, ev_file.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def read_events(self, sha256: str) -> list[dict[str, Any]]:
        ev_file = self.events_path(sha256)
        if not ev_file.is_file():
            return []
        out: list[dict[str, Any]] = []
        for line in ev_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return out

    def withdraw(self, sha256: str) -> PolicyEntry | None:
        """Mark a policy withdrawn without deleting its bytes or parsed snapshot."""
        pg = self._pg()
        if pg is not None:
            d = pg.withdraw(sha256)
            return self._dict_to_entry(d) if d is not None else None
        with self._lock, self._connect() as con:
            row = con.execute(
                "SELECT * FROM policies WHERE sha256 = ? OR short_sha = ? LIMIT 1",
                (sha256, sha256),
            ).fetchone()
            if row is None:
                return None
            full_sha = str(row["sha256"])
            con.execute(
                "UPDATE policies SET status = 'withdrawn' WHERE sha256 = ?", (full_sha,)
            )
            con.commit()
            updated = con.execute(
                "SELECT * FROM policies WHERE sha256 = ?", (full_sha,)
            ).fetchone()
            return self._row_to_entry(updated) if updated is not None else None

    def delete(self, sha256: str) -> bool:
        """Remove a policy's row, PDF, parsed clauses and index. The caller records who did it."""
        entry = self.get(sha256)
        if entry is None:
            return False
        pg = self._pg()
        if pg is not None:
            pg.delete(entry.sha256)
        else:
            with self._lock, self._connect() as con:
                con.execute("DELETE FROM policies WHERE sha256 = ?", (entry.sha256,))
                con.commit()
        self.remove_files(entry.sha256)
        return True

    def remove_files(self, sha256: str) -> None:
        pdir = self.policy_dir(sha256)
        if pdir.is_dir():
            gc.collect()  # sqlite handles left open by readers would stop the removal on Windows
            shutil.rmtree(pdir)

    def reset_parse_attempt(self, sha256: str) -> None:
        """Forget an earlier failed reading, so its error is not shown for the new one."""
        self.events_path(sha256).unlink(missing_ok=True)
        pg = self._pg()
        if pg is not None:
            pg.clear_parse_error(sha256)
            return
        with self._lock, self._connect() as con:
            con.execute("UPDATE policies SET error = NULL WHERE sha256 = ?", (sha256,))
            con.commit()

    @staticmethod
    def referencing_runs(sha256: str, jobs: list[dict[str, Any]]) -> list[str]:
        """Return run_ids whose job.json references this policy (full or short hash)."""
        short = sha256[:12]
        out: list[str] = []
        for j in jobs:
            ref = j.get("reference") or {}
            pol_sha = str(ref.get("policy_sha") or "")
            if pol_sha and (pol_sha == sha256 or pol_sha == short or sha256.startswith(pol_sha)):
                out.append(str(j["run_id"]))
        return out
