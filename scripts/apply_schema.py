"""Create the VINCARA tables in an EMPTY Postgres database.

    python scripts/apply_schema.py --expect-host 127.0.0.1

Reads DATABASE_URL. Never prints it. Stops if the database already has tables.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

EXPECTED_TABLES = 23


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--expect-host", required=True, help="host or socket folder you mean to use")
    args = ap.parse_args()

    import psycopg
    from dotenv import load_dotenv
    from psycopg.conninfo import conninfo_to_dict

    from src.db.connection import normalize_pg_url

    load_dotenv(REPO_ROOT / ".env", override=False)
    url = normalize_pg_url(os.environ.get("DATABASE_URL", ""))
    if not url.startswith("postgresql://"):
        print("STOP: DATABASE_URL is not a Postgres address")
        return 1
    if conninfo_to_dict(url).get("host") != args.expect_host:
        print("STOP: DATABASE_URL points to a different host than --expect-host")
        return 1

    pg_dir = REPO_ROOT / "db" / "postgres"
    files = [pg_dir / "schema.sql", *sorted((pg_dir / "migrations").glob("*.sql"))]
    count_sql = "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
    with psycopg.connect(url, connect_timeout=15) as con:  # one transaction: all or nothing
        if con.execute(count_sql).fetchone()[0]:
            print("STOP: this database already has tables")
            return 1
        for f in files:
            con.execute(f.read_text(encoding="utf-8"))
            print(f"applied: {f.name}")
        n = con.execute(count_sql).fetchone()[0]
        if n != EXPECTED_TABLES:
            con.rollback()
            print(f"STOP: expected {EXPECTED_TABLES} tables, got {n}; nothing was saved")
            return 1
    print(f"tables: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
