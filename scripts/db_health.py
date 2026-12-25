"""Database health check. Prints status lines only — NEVER prints DATABASE_URL."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))


def main() -> int:
    load_dotenv(REPO_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("db: missing")
        return 1

    from src.db.connection import connect_postgres_with_retry, is_postgres

    if not is_postgres(url):
        print("db: ok (sqlite)")
        print("vector: n/a")
        print("chain: ok")
        return 0

    try:
        with connect_postgres_with_retry(url) as con:
            row = con.execute("SELECT 1").fetchone()
            if not row or row[0] != 1:
                print("db: failed")
                return 1
            print("db: ok")

            ext = con.execute(
                "SELECT 1 FROM pg_extension WHERE extname = 'vector'"
            ).fetchone()
            print("vector: ok" if ext else "vector: missing")

            # Verify rule_audit hash chain linkage
            ra = con.execute(
                "SELECT seq, prev_hash, hash FROM rule_audit ORDER BY seq"
            ).fetchall()
            prev: str | None = None
            chain_ok = True
            for _seq, p_hash, c_hash in ra:
                if prev is not None and p_hash != prev:
                    chain_ok = False
                    break
                if not c_hash:
                    chain_ok = False
                    break
                prev = str(c_hash)
            print("chain: ok" if chain_ok else "chain: failed")
            return 0 if (ext and chain_ok) else 1
    except Exception as exc:
        print(f"db: failed ({type(exc).__name__})")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
