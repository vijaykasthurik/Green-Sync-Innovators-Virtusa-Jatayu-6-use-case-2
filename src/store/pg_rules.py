"""The rule store on Postgres. All behaviour stays in RuleStore; only the connection differs."""

from __future__ import annotations

from typing import Any

from src.contracts.rule import RuleStatus, RuleVersion
from src.db.connection import connect_postgres_with_retry
from src.store.rules import RuleStore, _row_to_rule


class _Con:
    """Lets RuleStore's SQLite-style calls run on a pooled Postgres connection."""

    def __init__(self, url: str) -> None:
        self._cm: Any = connect_postgres_with_retry(url)
        self._con = self._cm.__enter__()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> Any:
        from psycopg.rows import dict_row

        cur = self._con.cursor(row_factory=dict_row)
        if sql.strip().upper().startswith("BEGIN"):
            # Postgres is already in a transaction. The lock lets one writer in at a time, so
            # two writers cannot both extend the same end of the audit chain.
            return cur.execute("SELECT pg_advisory_xact_lock(hashtext('rule_store'))")
        return cur.execute(sql.replace("?", "%s"), params)

    def commit(self) -> None:
        self._con.commit()

    def rollback(self) -> None:
        self._con.rollback()

    def close(self) -> None:
        if self._cm is not None:
            cm, self._cm = self._cm, None
            cm.__exit__(None, None, None)

    def __enter__(self) -> _Con:
        return self

    def __exit__(self, kind: Any, exc: Any, tb: Any) -> None:
        if kind is not None:
            self._con.rollback()
        self.close()


class PgRuleStore(RuleStore):
    def __init__(self, url: str) -> None:  # tables come from db/postgres, never from here
        self._url = url

    def _connect(self) -> Any:
        return _Con(self._url)

    def list_by_status(self, *statuses: RuleStatus) -> list[RuleVersion]:
        marks = ",".join("?" * len(statuses))
        with self._connect() as con:
            rows = con.execute(
                f"SELECT * FROM rule_versions WHERE status IN ({marks}) ORDER BY row_seq",
                tuple(s.value for s in statuses),
            ).fetchall()
        return [_row_to_rule(r) for r in rows]
