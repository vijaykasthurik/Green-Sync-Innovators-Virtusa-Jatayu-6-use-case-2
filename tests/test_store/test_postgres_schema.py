"""Verification tests for the Postgres schema guarantees and migration script.

The three engine-level guarantees are checked statically always (so missing
triggers or unique index fail CI even without a Postgres daemon), and executed
live against Postgres whenever ``TEST_POSTGRES_URL`` is set.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "db" / "postgres" / "schema.sql"
MIGRATE_PATH = REPO_ROOT / "scripts" / "migrate_to_postgres.py"


def _schema_text() -> str:
    return SCHEMA_PATH.read_text(encoding="utf-8")


def test_schema_enforces_rule_versions_no_update_trigger() -> None:
    sql = _schema_text()
    assert re.search(
        r"CREATE\s+TRIGGER\s+rule_versions_no_update\s+BEFORE\s+UPDATE\b",
        sql,
        re.IGNORECASE,
    ), "Missing rule_versions_no_update BEFORE UPDATE trigger in Postgres schema"


def test_schema_enforces_rule_versions_no_delete_trigger() -> None:
    sql = _schema_text()
    assert re.search(
        r"CREATE\s+TRIGGER\s+rule_versions_no_delete\s+BEFORE\s+DELETE\b",
        sql,
        re.IGNORECASE,
    ), "Missing rule_versions_no_delete BEFORE DELETE trigger in Postgres schema"


def test_schema_enforces_single_live_rule_version_unique_index() -> None:
    sql = _schema_text()
    assert re.search(
        r"CREATE\s+UNIQUE\s+INDEX\s+IF\s+NOT\s+EXISTS\s+rule_versions_one_live\s+"
        r"ON\s+rule_versions\s*\(\s*rule_id\s*\)\s+WHERE\s+status\s*=\s*'live'",
        sql,
        re.IGNORECASE,
    ), "Missing rule_versions_one_live partial UNIQUE INDEX in Postgres schema"


def test_schema_enforces_append_only_chain_triggers() -> None:
    sql = _schema_text()
    for tbl in ("rule_audit", "audit_events", "issues_chain"):
        assert f"CREATE TRIGGER {tbl}_no_update" in sql
        assert f"CREATE TRIGGER {tbl}_no_delete" in sql


def test_migration_script_never_deletes_local_files() -> None:
    src = MIGRATE_PATH.read_text(encoding="utf-8")
    for forbidden in (".unlink(", "os.remove(", "shutil.rmtree(", "rmdir("):
        assert forbidden not in src, f"Migration script must never call {forbidden}"


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="No TEST_POSTGRES_URL configured (live Postgres trigger check deferred).",
)
def test_live_postgres_rule_version_guarantees() -> None:
    import psycopg  # type: ignore[import-not-found]

    url = os.environ["TEST_POSTGRES_URL"]
    with psycopg.connect(url) as con:
        con.execute(_schema_text())
        con.execute(
            """
            INSERT INTO rule_versions
            (rule_id, version, status, dsl, created_at, created_by)
            VALUES ('R-TEST', 1, 'live', 'IF a == 1 THEN x = 1', '2026-12-25T00:00:00Z', 'test')
            """
        )
        # 1) UPDATE must fail
        with pytest.raises(psycopg.errors.RaiseException):
            with con.transaction():
                con.execute("UPDATE rule_versions SET dsl = 'tampered' WHERE rule_id = 'R-TEST'")
        # 2) DELETE must fail
        with pytest.raises(psycopg.errors.RaiseException):
            with con.transaction():
                con.execute("DELETE FROM rule_versions WHERE rule_id = 'R-TEST'")
        # 3) Second live version for the same rule must fail
        with pytest.raises(psycopg.errors.UniqueViolation):
            with con.transaction():
                con.execute(
                    """
                    INSERT INTO rule_versions
                    (rule_id, version, status, dsl, created_at, created_by)
                    VALUES ('R-TEST', 2, 'live', 'IF a == 2 THEN x = 2',
                            '2026-12-25T00:00:00Z', 'test')
                    """
                )
        con.rollback()
