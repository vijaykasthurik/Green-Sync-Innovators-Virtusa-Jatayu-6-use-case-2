"""The one place that decides where the rule book lives."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from src.db.connection import is_postgres, normalize_pg_url
from src.store.rules import RuleStore

try:
    import psycopg
except ImportError:  # the Postgres extra is optional
    STORE_ERRORS: tuple[type[Exception], ...] = (sqlite3.Error,)
    DUPLICATE_ERRORS: tuple[type[Exception], ...] = (sqlite3.IntegrityError,)
else:
    STORE_ERRORS = (sqlite3.Error, psycopg.Error)
    DUPLICATE_ERRORS = (sqlite3.IntegrityError, psycopg.errors.UniqueViolation)


def rules_in_postgres() -> bool:
    return is_postgres(os.environ.get("DATABASE_URL", ""))


def open_rule_store(sqlite_path: str | Path) -> RuleStore:
    """Postgres when DATABASE_URL is a Postgres address, otherwise the local file."""
    if rules_in_postgres():
        from src.store.pg_rules import PgRuleStore

        return PgRuleStore(normalize_pg_url(os.environ["DATABASE_URL"]))
    return RuleStore(sqlite_path)
