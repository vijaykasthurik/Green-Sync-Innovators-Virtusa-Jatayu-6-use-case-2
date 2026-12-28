"""Postgres-backed lifecycle Ledger (signatures, scorings, shadow evaluations, served decisions)."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.audit.c6 import AuditEvent
from src.audit.pg_audit import _append_on_con
from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url
from src.db.stores.pg_backend import PgAuditStore
from src.rollout.ledger import _TABLES, Ledger


class PgLedger(Ledger):
    """Drop-in Postgres ``Ledger`` using migration 008 tables + ``audit_events``."""

    def __init__(self, url: str) -> None:
        self._url = normalize_pg_url(url)
        self.db_path = "postgres://lifecycle"
        self._lock = threading.RLock()
        self._tx = threading.local()
        self._audit = PgAuditStore(self._url)

    def _active_con(self) -> Any | None:
        return getattr(self._tx, "con", None)

    def _q(self, sql: str) -> str:
        return sql.replace(" NOTNULL", " IS NOT NULL").replace("?", "%s")

    def append(self, event: AuditEvent) -> str:
        con = self._active_con()
        if con is not None:
            return _append_on_con(con, event)
        return self._audit.append(event)

    def list_events(self, trace_id: str | None = None) -> list[dict[str, Any]]:
        return self._audit.list_events(trace_id=trace_id)

    def verify_chain(self) -> bool:
        with connect_postgres_with_retry(self._url) as con:
            tids = [
                r[0]
                for r in con.execute(
                    "SELECT DISTINCT trace_id FROM audit_events WHERE trace_id LIKE %s ORDER BY 1",
                    ("rule:%",),
                ).fetchall()
            ]
        return all(bool(self._audit.verify_chain(trace_id=t)["verified"]) for t in tids)

    def _insert_on(self, con: Any, table: str, row: dict[str, Any]) -> None:
        if table not in _TABLES:
            raise ValueError(f"Unknown table: {table}")
        names = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        con.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values()))

    def write(
        self,
        event: AuditEvent,
        table: str | None = None,
        row: dict[str, Any] | None = None,
        *,
        check: Callable[[], None] | None = None,
    ) -> None:
        """Atomically lock, run ``check``, insert optional row, and append audit event."""
        with self._lock:
            with connect_postgres_with_retry(self._url) as con:
                self._tx.con = con
                try:
                    con.execute("SELECT pg_advisory_xact_lock(hashtext('lifecycle_ledger'))")
                    if check:
                        check()
                    if table is not None and row is not None:
                        self._insert_on(con, table, row)
                    _append_on_con(con, event)
                    con.commit()
                except BaseException:
                    con.rollback()
                    raise
                finally:
                    self._tx.con = None

    def record(self, table: str, row: dict[str, Any]) -> None:
        """Insert one traffic row (shadow_evaluations or served_decisions)."""
        with self._lock:
            with connect_postgres_with_retry(self._url) as con:
                try:
                    self._insert_on(con, table, row)
                    con.commit()
                except BaseException:
                    con.rollback()
                    raise

    def rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        from psycopg.rows import dict_row

        active = self._active_con()
        if active is not None:
            cur = active.cursor(row_factory=dict_row)
            return list(cur.execute(self._q(sql), params).fetchall())
        with connect_postgres_with_retry(self._url) as con:
            cur = con.cursor(row_factory=dict_row)
            return list(cur.execute(self._q(sql), params).fetchall())

    def count(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        active = self._active_con()
        if active is not None:
            row = active.execute(self._q(sql), params).fetchone()
            return int((row[0] if row else 0) or 0)
        with connect_postgres_with_retry(self._url) as con:
            row = con.execute(self._q(sql), params).fetchone()
            return int((row[0] if row else 0) or 0)

    def close(self) -> None:
        return None


def ledger_in_postgres() -> bool:
    return is_postgres(os.environ.get("DATABASE_URL", ""))


def open_ledger(sqlite_path: str | Path) -> Ledger:
    """Postgres when ``DATABASE_URL`` is Postgres, otherwise SQLite ``Ledger``."""
    raw = os.environ.get("DATABASE_URL", "")
    if is_postgres(raw):
        return PgLedger(raw)
    return Ledger(sqlite_path)
