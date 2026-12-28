"""Postgres-backed append-only hash-chained logs for decisions, reviews, and user_actions.

Matches ``src.api.storage.ChainedLog`` and ``PgAuthStore.append_user_action`` exactly.
Falls back to local JSONL ``ChainedLog`` when ``DATABASE_URL`` is not Postgres.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from src.api.storage import ChainedLog, _canon
from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url

_ALLOWED_TABLES = frozenset({"decisions", "reviews", "user_actions"})


class PgChainedLog:
    """Append-only hash-chained JSONB log stored in Postgres."""

    GENESIS = ChainedLog.GENESIS

    def __init__(self, table: str, url: str) -> None:
        if table not in _ALLOWED_TABLES:
            raise ValueError(f"Unsupported chained log table: {table}")
        self.table = table
        self._url = normalize_pg_url(url)
        self.path = Path(f"postgres://{table}")

    def append(self, record: dict[str, Any]) -> dict[str, Any]:
        with connect_postgres_with_retry(self._url) as con:
            try:
                con.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (self.table,))
                row = con.execute(
                    f"SELECT payload->>'hash' FROM {self.table} ORDER BY seq DESC LIMIT 1"
                ).fetchone()
                prev = str(row[0]) if (row and row[0]) else self.GENESIS
                body = {**record, "prev_hash": prev}
                body["hash"] = hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()
                con.execute(
                    f"INSERT INTO {self.table} (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                    (body.get("run_id"), body.get("ts"), json.dumps(body, default=str)),
                )
                con.commit()
                return body
            except BaseException:
                con.rollback()
                raise

    def iter_raw(self) -> Iterator[dict[str, Any]]:
        with connect_postgres_with_retry(self._url) as con:
            rows = con.execute(f"SELECT payload FROM {self.table} ORDER BY seq ASC").fetchall()
        for (raw,) in rows:
            yield dict(raw) if isinstance(raw, dict) else json.loads(raw)

    def verify(self) -> tuple[bool, int | None]:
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


def _open_log(table: str, jsonl_path: Path) -> Any:
    raw = os.environ.get("DATABASE_URL", "")
    if is_postgres(raw):
        return PgChainedLog(table, raw)
    return ChainedLog(jsonl_path)


def open_decisions_log(jsonl_path: Path) -> Any:
    return _open_log("decisions", jsonl_path)


def open_reviews_log(jsonl_path: Path) -> Any:
    return _open_log("reviews", jsonl_path)


def open_actions_log(jsonl_path: Path) -> Any:
    return _open_log("user_actions", jsonl_path)
