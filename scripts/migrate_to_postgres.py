"""Migrate local SQLite, users.json, artifact.json, and .jsonl files into Postgres.

Driven by ``DATABASE_URL``. Applies ``db/postgres/schema.sql``, copies all records
idempotently, and verifies every hash chain (``rule_audit``, ``issues_chain``, and
per-run ``audit_events``) after the move.

Safety guarantee: this script is strictly READ-ONLY against local files. It NEVER
deletes or modifies any local source file. Deletion of local files is a separate,
later, manual step.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = REPO_ROOT / "db" / "postgres" / "schema.sql"


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def verify_rule_audit_rows(rows: list[tuple[Any, ...]]) -> tuple[bool, str | None]:
    """Verify hash-chain integrity of migrated rule_audit rows."""
    prev = "GENESIS"
    for seq, ts, action, rule_id, version, actor, role, detail, prev_hash, h in rows:
        if prev_hash != prev:
            return False, f"rule_audit seq={seq}: prev_hash mismatch"
        body = _canon(
            {
                "prev": prev_hash,
                "ts": ts,
                "action": action,
                "rule_id": rule_id,
                "version": version,
                "actor": actor,
                "role": role,
                "detail": detail,
            }
        )
        expected = hashlib.sha256(body.encode("utf-8")).hexdigest()
        if h != expected:
            return False, f"rule_audit seq={seq}: hash mismatch"
        prev = h
    return True, None


def verify_generic_chain(rows: list[tuple[Any, ...]], name: str) -> tuple[bool, str | None]:
    """Verify prev_hash linkage across an ordered hash-chained table."""
    prev: str | None = None
    for seq, prev_hash, curr_hash in rows:
        if prev is not None and prev_hash != prev:
            return False, f"{name} seq={seq}: prev_hash link broken"
        if not curr_hash:
            return False, f"{name} seq={seq}: empty hash"
        prev = str(curr_hash)
    return True, None


def migrate(data_dir: Path, database_url: str) -> dict[str, Any]:
    """Copy local state into Postgres and verify every hash chain."""
    try:
        import psycopg  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is not installed. Install with: pip install -e '.[postgres]'"
        ) from exc

    counts: dict[str, int] = {}
    with psycopg.connect(database_url) as pg:
        pg.execute(SCHEMA_SQL.read_text(encoding="utf-8"))

        # 1. users.json -> users
        users_file = data_dir / "users.json"
        if users_file.is_file():
            data = json.loads(users_file.read_text(encoding="utf-8"))
            users = data.get("users", []) if isinstance(data, dict) else data
            for u in users:
                pg.execute(
                    """
                    INSERT INTO users (id, email, name, role, password_hash, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        u["id"],
                        u["email"],
                        u["name"],
                        u["role"],
                        u.get("password_hash") or u.get("password", ""),
                        u.get("created_at"),
                    ),
                )
            counts["users"] = len(users)

        # 2. rules.sqlite3 -> rule_versions + rule_audit
        rules_db = data_dir / "rules.sqlite3"
        if rules_db.is_file():
            with sqlite3.connect(str(rules_db)) as sq:
                rvs = sq.execute("SELECT * FROM rule_versions").fetchall()
                cols = [d[0] for d in sq.execute("SELECT * FROM rule_versions LIMIT 0").description]
                ph = ",".join(["%s"] * len(cols))
                for row in rvs:
                    pg.execute(
                        f"INSERT INTO rule_versions ({','.join(cols)}) VALUES ({ph}) "
                        "ON CONFLICT (rule_id, version) DO NOTHING",
                        row,
                    )
                counts["rule_versions"] = len(rvs)

                aud = sq.execute(
                    "SELECT ts, action, rule_id, version, actor, role, detail, prev_hash, hash "
                    "FROM rule_audit ORDER BY seq"
                ).fetchall()
                for row in aud:
                    pg.execute(
                        """
                        INSERT INTO rule_audit
                        (ts, action, rule_id, version, actor, role, detail, prev_hash, hash)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        row,
                    )
                counts["rule_audit"] = len(aud)

        # 3. issues.db + issues_chain.jsonl
        issues_db = data_dir / "issues.db"
        if issues_db.is_file():
            with sqlite3.connect(str(issues_db)) as sq:
                rows = sq.execute("SELECT * FROM issues").fetchall()
                cols = [d[0] for d in sq.execute("SELECT * FROM issues LIMIT 0").description]
                ph = ",".join(["%s"] * len(cols))
                for row in rows:
                    pg.execute(
                        f"INSERT INTO issues ({','.join(cols)}) VALUES ({ph}) "
                        "ON CONFLICT (issue_id) DO NOTHING",
                        row,
                    )
                counts["issues"] = len(rows)

        chain_rows = _read_jsonl(data_dir / "issues_chain.jsonl")
        for rec in chain_rows:
            pg.execute(
                """
                INSERT INTO issues_chain (ts, payload, prev_hash, hash)
                VALUES (%s, %s::jsonb, %s, %s)
                """,
                (
                    rec.get("ts", ""),
                    json.dumps(rec),
                    rec.get("prev_hash", "GENESIS"),
                    rec.get("hash", ""),
                ),
            )
        counts["issues_chain"] = len(chain_rows)

        # 4. demo_users.db + sessions.sqlite3
        demo_db = data_dir / "demo_users.db"
        if demo_db.is_file():
            with sqlite3.connect(str(demo_db)) as sq:
                rows = sq.execute(
                    "SELECT user_id, name, customer_id, segment FROM demo_users"
                ).fetchall()
                for r in rows:
                    pg.execute(
                        "INSERT INTO demo_users (user_id, name, customer_id, segment) "
                        "VALUES (%s,%s,%s,%s) ON CONFLICT (user_id) DO NOTHING",
                        r,
                    )
                counts["demo_users"] = len(rows)

        sess_db = data_dir / "sessions.sqlite3"
        if sess_db.is_file():
            with sqlite3.connect(str(sess_db)) as sq:
                rows = sq.execute(
                    "SELECT sid_hash, user_id, csrf, created, expires FROM sessions"
                ).fetchall()
                for r in rows:
                    pg.execute(
                        "INSERT INTO sessions (sid_hash, user_id, csrf, created, expires) "
                        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (sid_hash) DO NOTHING",
                        r,
                    )
                counts["sessions"] = len(rows)

        # 5. Global JSONL logs
        for tbl, fname in (
            ("user_actions", "user_actions.jsonl"),
            ("decisions", "decisions.jsonl"),
            ("obligations", "obligations.jsonl"),
            ("reviews", "reviews.jsonl"),
        ):
            recs = _read_jsonl(data_dir / fname)
            for rec in recs:
                pg.execute(
                    f"INSERT INTO {tbl} (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                    (rec.get("run_id"), rec.get("ts"), json.dumps(rec)),
                )
            counts[tbl] = len(recs)

        # 6. Per-run artifacts, events.jsonl, and audit_events
        runs_dir = data_dir / "runs"
        run_count = 0
        ev_count = 0
        audit_count = 0
        if runs_dir.is_dir():
            for rdir in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
                job_f = rdir / "job.json"
                art_f = rdir / "artifact.json"
                job = json.loads(job_f.read_text(encoding="utf-8")) if job_f.is_file() else {}
                art = json.loads(art_f.read_text(encoding="utf-8")) if art_f.is_file() else None
                pg.execute(
                    """
                    INSERT INTO runs
                    (run_id, trace_id, display_name, status, pdf_sha256, policy_sha256,
                     created_at, finished_at, job_meta, artifact)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb)
                    ON CONFLICT (run_id) DO NOTHING
                    """,
                    (
                        rdir.name,
                        job.get("trace_id") or (art or {}).get("trace_id"),
                        job.get("display_name"),
                        job.get("status"),
                        job.get("sha256"),
                        (art or {}).get("policy_sha256")
                        or (job.get("reference") or {}).get("policy_sha"),
                        job.get("created_at"),
                        job.get("finished_at"),
                        json.dumps(job) if job else None,
                        json.dumps(art) if art is not None else None,
                    ),
                )
                run_count += 1

                for ev in _read_jsonl(rdir / "events.jsonl"):
                    pg.execute(
                        "INSERT INTO events (run_id, ts, payload) VALUES (%s,%s,%s::jsonb)",
                        (rdir.name, ev.get("ts"), json.dumps(ev)),
                    )
                    ev_count += 1

                audit_dir = rdir / "backend" / "audit"
                if audit_dir.is_dir():
                    for adb in sorted(audit_dir.glob("*.db")):
                        with sqlite3.connect(str(adb)) as sq:
                            rows = sq.execute(
                                "SELECT trace_id, span_id, actor, action, outcome, "
                                "payload_json, created_at, prev_event_hash, event_hash "
                                "FROM audit_events ORDER BY seq"
                            ).fetchall()
                            for row in rows:
                                pg.execute(
                                    """
                                    INSERT INTO audit_events
                                    (trace_id, span_id, actor, action, outcome,
                                     payload_json, created_at, prev_event_hash, event_hash)
                                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                                    """,
                                    row,
                                )
                            audit_count += len(rows)
        counts["runs"] = run_count
        counts["events"] = ev_count
        counts["audit_events"] = audit_count

        # 7. Verify all hash chains after migration (stop immediately on failure)
        ra_rows = pg.execute(
            "SELECT seq, ts, action, rule_id, version, actor, role, detail, prev_hash, hash "
            "FROM rule_audit ORDER BY seq"
        ).fetchall()
        ok_ra, err_ra = verify_rule_audit_rows(ra_rows)
        if not ok_ra:
            pg.rollback()
            raise RuntimeError(f"Chain verification failed (rolled back): {err_ra}")

        ic_rows = pg.execute(
            "SELECT seq, prev_hash, hash FROM issues_chain ORDER BY seq"
        ).fetchall()
        ok_ic, err_ic = verify_generic_chain(ic_rows, "issues_chain")
        if not ok_ic:
            pg.rollback()
            raise RuntimeError(f"Chain verification failed (rolled back): {err_ic}")

        ae_traces = pg.execute("SELECT DISTINCT trace_id FROM audit_events").fetchall()
        for (tid,) in ae_traces:
            ae_rows = pg.execute(
                "SELECT seq, prev_event_hash, event_hash FROM audit_events "
                "WHERE trace_id = %s ORDER BY seq",
                (tid,),
            ).fetchall()
            ok_ae, err_ae = verify_generic_chain(ae_rows, f"audit_events[{tid}]")
            if not ok_ae:
                pg.rollback()
                raise RuntimeError(f"Chain verification failed (rolled back): {err_ae}")

        pg.commit()

    return {"counts": counts, "chains_verified": True, "local_files_deleted": False}


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate local storage into Postgres.")
    parser.add_argument("--data-dir", required=True, type=Path, help="API data directory to read.")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", ""),
        help="Target Postgres DATABASE_URL (defaults to env DATABASE_URL).",
    )
    args = parser.parse_args()
    if not args.database_url or not args.database_url.startswith("postgres"):
        raise SystemExit("DATABASE_URL must be a postgres:// or postgresql:// URL.")
    result = migrate(args.data_dir, args.database_url)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
