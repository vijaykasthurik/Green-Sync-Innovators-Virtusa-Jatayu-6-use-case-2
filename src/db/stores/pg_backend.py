"""Postgres storage backends using DATABASE_URL via src.db.connection."""

from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.audit.alias import alias_names
from src.audit.c6 import AuditEvent, AuditLog, _canonical_json, _compute_hash
from src.db.connection import connect_postgres_with_retry


def _pg_url(url: str | None = None) -> str:
    return (url if url is not None else os.environ.get("DATABASE_URL", "")).strip()


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def _parse_vec(raw: Any) -> list[float]:
    if isinstance(raw, list):
        return [float(x) for x in raw]
    s = str(raw).strip().strip("[]")
    if not s:
        return []
    return [float(x) for x in s.split(",")]


_PATH_CFG_KEYS = (
    "llm_cache_dir",
    "ocr_cache_dir",
    "ingestion_db",
    "profile",
    "policy_pdf",
    "policy_store_dir",
    "rules",
    "active_obligations",
)


def _dehydrate_path(raw: str | None, *, repo_root: Path) -> str | None:
    if not raw:
        return None
    try:
        return Path(raw).resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return raw


def _hydrate_path(raw: str | None, *, repo_root: Path) -> str | None:
    if not raw:
        return None
    p = Path(raw)
    return str(p if p.is_absolute() else (repo_root / p))


def _dehydrate_job(job: dict[str, Any]) -> dict[str, Any]:
    """Strip machine-local absolute REPO_ROOT prefixes before writing shared Postgres rows."""
    from src.api.config import REPO_ROOT

    out = dict(job)
    cfg = out.get("worker_config")
    if isinstance(cfg, dict):
        new_cfg = dict(cfg)
        new_cfg["repo_root"] = None
        for k in _PATH_CFG_KEYS:
            if new_cfg.get(k) is not None:
                new_cfg[k] = _dehydrate_path(new_cfg[k], repo_root=REPO_ROOT)
        if isinstance(new_cfg.get("policy_pdfs"), list):
            new_cfg["policy_pdfs"] = [
                _dehydrate_path(p, repo_root=REPO_ROOT) for p in new_cfg["policy_pdfs"]
            ]
        out["worker_config"] = new_cfg
    return out


def _hydrate_job(job: dict[str, Any]) -> dict[str, Any]:
    """Resolve portable relative worker_config paths against this machine's REPO_ROOT."""
    from src.api.config import REPO_ROOT

    cfg = job.get("worker_config")
    if isinstance(cfg, dict):
        new_cfg = dict(cfg)
        owner_root = job.get("owner_root")
        if new_cfg.get("repo_root") is None and owner_root in (None, str(REPO_ROOT)):
            new_cfg["repo_root"] = str(REPO_ROOT)
        target_root = Path(new_cfg["repo_root"]) if new_cfg.get("repo_root") else REPO_ROOT
        for k in _PATH_CFG_KEYS:
            if new_cfg.get(k) is not None:
                new_cfg[k] = _hydrate_path(new_cfg[k], repo_root=target_root)
        if isinstance(new_cfg.get("policy_pdfs"), list):
            new_cfg["policy_pdfs"] = [
                _hydrate_path(p, repo_root=target_root) for p in new_cfg["policy_pdfs"]
            ]
        job["worker_config"] = new_cfg
    return job


class PgRunStore:
    def __init__(self, url: str | None = None) -> None:
        self._url = url
        self._art_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._job_cache: dict[str, tuple[float, dict[str, Any] | None]] = {}

    def _connect(self) -> Any:
        return connect_postgres_with_retry(_pg_url(self._url))

    def get_job(self, run_id: str) -> dict[str, Any] | None:
        now = time.monotonic()
        cached = self._job_cache.get(run_id)
        if cached and now - cached[0] < 30.0:
            return dict(cached[1]) if cached[1] is not None else None
        with self._connect() as con:
            row = con.execute("SELECT job_meta FROM runs WHERE run_id = %s", (run_id,)).fetchone()
        if not row or row[0] is None:
            return None
        job = dict(row[0]) if isinstance(row[0], dict) else json.loads(row[0])
        if job.get("status") in ("succeeded", "failed", "cancelled"):
            self._job_cache[run_id] = (now, job)
        return _hydrate_job(dict(job))

    def save_job(self, job: dict[str, Any]) -> None:
        run_id = job["run_id"]
        self._job_cache.pop(run_id, None)
        stored_job = _dehydrate_job(job)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO runs
                  (run_id, trace_id, display_name, status, pdf_sha256, policy_sha256,
                   created_at, finished_at, job_meta)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (run_id) DO UPDATE SET
                  trace_id = COALESCE(EXCLUDED.trace_id, runs.trace_id),
                  display_name = EXCLUDED.display_name,
                  status = EXCLUDED.status,
                  pdf_sha256 = COALESCE(EXCLUDED.pdf_sha256, runs.pdf_sha256),
                  policy_sha256 = COALESCE(EXCLUDED.policy_sha256, runs.policy_sha256),
                  created_at = COALESCE(EXCLUDED.created_at, runs.created_at),
                  finished_at = EXCLUDED.finished_at,
                  job_meta = EXCLUDED.job_meta
                """,
                (
                    run_id,
                    stored_job.get("trace_id"),
                    stored_job.get("display_name"),
                    stored_job.get("status"),
                    stored_job.get("sha256"),
                    (stored_job.get("reference") or {}).get("policy_sha"),
                    stored_job.get("created_at"),
                    stored_job.get("finished_at"),
                    json.dumps(stored_job, default=str),
                ),
            )
            con.commit()

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT job_meta FROM runs WHERE job_meta IS NOT NULL "
                "ORDER BY COALESCE(created_at, '') DESC"
            ).fetchall()
        out = [
            _hydrate_job(dict(r[0]) if isinstance(r[0], dict) else json.loads(r[0]))
            for r in rows
        ]
        out.sort(key=lambda j: j.get("created_at", ""), reverse=True)
        return out

    def list_non_terminal_jobs(self, owner: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as con:
            if owner is not None:
                rows = con.execute(
                    "SELECT job_meta FROM runs "
                    "WHERE job_meta IS NOT NULL "
                    "AND status IN ('queued', 'starting', 'running') "
                    "AND job_meta->>'owner' = %s "
                    "ORDER BY COALESCE(created_at, '') DESC",
                    (owner,),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT job_meta FROM runs "
                    "WHERE job_meta IS NOT NULL "
                    "AND status IN ('queued', 'starting', 'running') "
                    "ORDER BY COALESCE(created_at, '') DESC"
                ).fetchall()
        out = [dict(r[0]) if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]
        out.sort(key=lambda j: j.get("created_at", ""), reverse=True)
        return out

    def list_summary_rows(
        self, run_id: str | None = None
    ) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
        """Batch-fetch run jobs, SQL-aggregated artifact summaries, and slim events in 2 queries."""
        run_id_filter = run_id
        summary_sql = """
            SELECT
              r.run_id,
              r.job_meta,
              (r.artifact IS NOT NULL) AS has_artifact,
              CASE WHEN r.artifact IS NULL THEN NULL ELSE jsonb_build_object(
                'a1_a2_same_family', r.artifact->'a1_a2_same_family',
                'a3_a4_same_family', r.artifact->'a3_a4_same_family',
                'used_fallback', r.artifact->'used_fallback',
                'http_429_count', r.artifact->'http_429_count',
                'blocked', r.artifact->'blocked',
                'any_model_fallback', EXISTS (
                  SELECT 1 FROM jsonb_each(
                    CASE WHEN jsonb_typeof(r.artifact->'models') = 'object'
                         THEN r.artifact->'models' ELSE '{}'::jsonb END
                  ) kv
                  WHERE jsonb_typeof(kv.value) = 'object'
                    AND COALESCE((kv.value->>'used_fallback')::boolean, false)
                ),
                'failed_pages', COALESCE(r.artifact->'document_record'->'failed_pages', '[]'::jsonb),
                'rule_versions', COALESCE(r.artifact->'rule_versions', '[]'::jsonb),
                'backtest', r.artifact->'backtest',
                'impact', r.artifact->'impact',
                'gate2', r.artifact->'gate2',
                'shadow', r.artifact->'shadow',
                'rollout', r.artifact->'rollout',
                'issues', COALESCE(r.artifact->'issues', '[]'::jsonb),
                'rulebook_update', r.artifact->'rulebook_update',
                'findings_confirmed', (
                  SELECT count(*) FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'findings') = 'array'
                         THEN r.artifact->'findings' ELSE '[]'::jsonb END
                  ) f
                  WHERE NOT (
                    (f->'l3_dispute_detail' IS NOT NULL
                     AND f->'l3_dispute_detail' NOT IN (
                       'null'::jsonb, '{}'::jsonb, '[]'::jsonb, '""'::jsonb, 'false'::jsonb
                     ))
                    OR COALESCE(f->>'obligation_id', '') LIKE '%%::disputed-%%'
                  )
                ),
                'findings_disputed', (
                  SELECT count(*) FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'findings') = 'array'
                         THEN r.artifact->'findings' ELSE '[]'::jsonb END
                  ) f
                  WHERE (
                    (f->'l3_dispute_detail' IS NOT NULL
                     AND f->'l3_dispute_detail' NOT IN (
                       'null'::jsonb, '{}'::jsonb, '[]'::jsonb, '""'::jsonb, 'false'::jsonb
                     ))
                    OR COALESCE(f->>'obligation_id', '') LIKE '%%::disputed-%%'
                  )
                ),
                'extra_disputes', (
                  SELECT count(*) FROM jsonb_object_keys(
                    CASE WHEN jsonb_typeof(r.artifact->'dispute_details') = 'object'
                         THEN r.artifact->'dispute_details' ELSE '{}'::jsonb END
                  ) k
                  WHERE NOT EXISTS (
                    SELECT 1 FROM jsonb_array_elements(
                      CASE WHEN jsonb_typeof(r.artifact->'findings') = 'array'
                           THEN r.artifact->'findings' ELSE '[]'::jsonb END
                    ) f
                    WHERE f->>'obligation_id' = k
                  )
                ),
                'set_aside', (
                  jsonb_array_length(
                    CASE WHEN jsonb_typeof(r.artifact->'rejected_quotes') = 'array'
                         THEN r.artifact->'rejected_quotes' ELSE '[]'::jsonb END
                  )
                  + jsonb_array_length(
                    CASE WHEN jsonb_typeof(r.artifact->'quarantined_obligations') = 'array'
                         THEN r.artifact->'quarantined_obligations' ELSE '[]'::jsonb END
                  )
                  + jsonb_array_length(
                    CASE WHEN jsonb_typeof(r.artifact->'policy_quarantined_obligations') = 'array'
                         THEN r.artifact->'policy_quarantined_obligations' ELSE '[]'::jsonb END
                  )
                ),
                'changes', (
                  SELECT COALESCE(sum(jsonb_array_length(
                    CASE WHEN jsonb_typeof(f->'change_intents') = 'array'
                         THEN f->'change_intents' ELSE '[]'::jsonb END
                  )), 0)
                  FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'findings') = 'array'
                         THEN r.artifact->'findings' ELSE '[]'::jsonb END
                  ) f
                ),
                'mismatches', (
                  SELECT COALESCE(sum(jsonb_array_length(
                    CASE WHEN jsonb_typeof(f->'diff'->'policy_vs_rule') = 'array'
                         THEN f->'diff'->'policy_vs_rule' ELSE '[]'::jsonb END
                  )), 0)
                  FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'findings') = 'array'
                         THEN r.artifact->'findings' ELSE '[]'::jsonb END
                  ) f
                ),
                'flagged_clauses', (
                  (SELECT count(*) FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'coverage_report'->'flagged_clauses') = 'array'
                         THEN r.artifact->'coverage_report'->'flagged_clauses' ELSE '[]'::jsonb END
                  ) c WHERE jsonb_typeof(c) = 'object')
                  + (SELECT count(*) FROM jsonb_array_elements(
                    CASE WHEN jsonb_typeof(r.artifact->'coverage_report'->'partial_flagged_clauses') = 'array'
                         THEN r.artifact->'coverage_report'->'partial_flagged_clauses' ELSE '[]'::jsonb END
                  ) c WHERE jsonb_typeof(c) = 'object')
                )
              ) END AS summary_meta
            FROM runs r
            WHERE r.job_meta IS NOT NULL
              AND (%s::text IS NULL OR r.run_id = %s::text)
            ORDER BY COALESCE(r.created_at, '') DESC
        """  # noqa: E501
        events_sql = """
            SELECT run_id, payload->>'stage', payload->>'kind', payload->>'status', payload->>'ts'
            FROM events
            WHERE (%s::text IS NULL OR run_id = %s::text)
            ORDER BY run_id, seq ASC
        """
        with self._connect() as con:
            run_rows = con.execute(summary_sql, (run_id_filter, run_id_filter)).fetchall()
            ev_rows = con.execute(events_sql, (run_id_filter, run_id_filter)).fetchall()
        items: list[dict[str, Any]] = []
        for run_id, job_meta, has_artifact, summary_meta in run_rows:
            job = dict(job_meta) if isinstance(job_meta, dict) else json.loads(job_meta)
            meta = (
                dict(summary_meta)
                if isinstance(summary_meta, dict)
                else (json.loads(summary_meta) if summary_meta else None)
            )
            items.append(
                {"run_id": run_id, "job": job, "has_artifact": bool(has_artifact), "meta": meta}
            )
        items.sort(key=lambda x: x["job"].get("created_at", ""), reverse=True)
        events_by_run: dict[str, list[dict[str, Any]]] = {}
        for run_id, stage, kind, status, ts in ev_rows:
            events_by_run.setdefault(run_id, []).append(
                {"stage": stage, "kind": kind, "status": status, "ts": ts}
            )
        return items, events_by_run

    def get_artifact(self, run_id: str) -> dict[str, Any] | None:
        now = time.monotonic()
        cached = self._art_cache.get(run_id)
        if cached and now - cached[0] < 30.0:
            return cached[1]
        with self._connect() as con:
            row = con.execute(
                "SELECT status, artifact FROM runs WHERE run_id = %s", (run_id,)
            ).fetchone()
        if not row or row[1] is None:
            return None
        status, raw_art = row[0], row[1]
        art = dict(raw_art) if isinstance(raw_art, dict) else json.loads(raw_art)
        # JSONB does not preserve object key insertion order; restore document order for clauses.
        if isinstance(art.get("clauses"), dict):
            art["clauses"] = dict(
                sorted(
                    art["clauses"].items(),
                    key=lambda kv: (
                        (kv[1] or {}).get("char_start")
                        if isinstance((kv[1] or {}).get("char_start"), int | float)
                        else 10**12
                    ),
                )
            )
        # Only cache terminal, non-None artifacts so worker writes are visible immediately.
        if status in ("succeeded", "failed", "cancelled"):
            self._art_cache[run_id] = (now, art)
        return art

    def put_artifact(self, run_id: str, artifact: dict[str, Any]) -> None:
        self._art_cache.pop(run_id, None)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO runs (run_id, trace_id, policy_sha256, artifact)
                VALUES (%s, %s, %s, %s::jsonb)
                ON CONFLICT (run_id) DO UPDATE SET
                  trace_id = COALESCE(EXCLUDED.trace_id, runs.trace_id),
                  policy_sha256 = COALESCE(EXCLUDED.policy_sha256, runs.policy_sha256),
                  artifact = EXCLUDED.artifact
                """,
                (
                    run_id,
                    artifact.get("trace_id"),
                    artifact.get("policy_sha256"),
                    json.dumps(artifact, default=str),
                ),
            )
            con.commit()

    def read_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT payload FROM events WHERE run_id = %s ORDER BY seq ASC",
                (run_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for (payload,) in rows:
            ev = dict(payload) if isinstance(payload, dict) else json.loads(payload)
            if int(ev.get("seq", 0)) > after:
                out.append(ev)
        return out

    def append_events(
        self,
        job: dict[str, Any],
        events: list[dict[str, Any]],
        ts: list[str] | None = None,
    ) -> None:
        if not events:
            return
        run_id = job["run_id"]
        with self._connect() as con:
            con.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"events:{run_id}",))
            seq = int(job.get("events_seq", 0))
            for i, ev in enumerate(events):
                seq += 1
                ev_ts = (ts[i] if ts else None) or datetime.now(UTC).isoformat()
                rec = {"seq": seq, "ts": ev_ts, **ev}
                con.execute(
                    "INSERT INTO events (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                    (run_id, ev_ts, json.dumps(rec, default=str)),
                )
            con.commit()
            job["events_seq"] = seq


class PgAuditStore:
    """Append-only SHA-256 hash-chained C6 audit store in Postgres."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url
        self._events_cache: dict[
            tuple[str | None, int, int], tuple[float, list[dict[str, Any]]]
        ] = {}

    def _connect(self) -> Any:
        return connect_postgres_with_retry(_pg_url(self._url))

    def append(self, event: AuditEvent) -> str:
        self._events_cache.clear()
        event = event.model_copy(update={"payload": alias_names(event.payload)})
        with self._connect() as con:
            con.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"audit_events:{event.trace_id}",),
            )
            row = con.execute(
                "SELECT event_hash, COALESCE(chain_seq, 0) FROM audit_events "
                "WHERE trace_id = %s ORDER BY seq DESC LIMIT 1",
                (event.trace_id,),
            ).fetchone()
            prev_hash = row[0] if row else AuditLog.GENESIS_HASH
            next_chain_seq = (int(row[1]) + 1) if row else 1
            event_hash = _compute_hash(prev_hash, event)
            con.execute(
                """
                INSERT INTO audit_events (
                  trace_id, span_id, actor, action, outcome,
                  payload_json, created_at, prev_event_hash, event_hash, chain_seq
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    event.trace_id,
                    event.span_id,
                    event.actor,
                    event.action,
                    event.outcome,
                    _canonical_json(event.payload),
                    event.created_at.isoformat(),
                    prev_hash,
                    event_hash,
                    next_chain_seq,
                ),
            )
            con.commit()
        return event_hash

    def list_events(
        self, trace_id: str | None = None, after_seq: int = 0, limit: int = 1_000_000
    ) -> list[dict[str, Any]]:
        ck = (trace_id, after_seq, limit)
        now = time.monotonic()
        if trace_id is not None:
            cached = self._events_cache.get(ck)
            if cached and now - cached[0] < 30.0:
                return list(cached[1])
        with self._connect() as con:
            if trace_id:
                rows = con.execute(
                    "SELECT COALESCE(chain_seq, seq), trace_id, span_id, actor, action, outcome, "
                    "payload_json, created_at, prev_event_hash, event_hash "
                    "FROM audit_events WHERE trace_id = %s AND COALESCE(chain_seq, seq) > %s "
                    "ORDER BY seq ASC LIMIT %s",
                    (trace_id, after_seq, limit),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT seq, trace_id, span_id, actor, action, outcome, "
                    "payload_json, created_at, prev_event_hash, event_hash "
                    "FROM audit_events WHERE seq > %s ORDER BY seq ASC LIMIT %s",
                    (after_seq, limit),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r[6])
            except json.JSONDecodeError:
                payload = {}
            out.append(
                {
                    "seq": r[0],
                    "trace_id": r[1],
                    "span_id": r[2],
                    "actor": r[3],
                    "action": r[4],
                    "outcome": r[5],
                    "payload": payload,
                    "created_at": r[7],
                    "prev_event_hash": r[8],
                    "event_hash": r[9],
                }
            )
        if trace_id is not None and len(out) > 0:
            self._events_cache[ck] = (now, out)
        return out

    @staticmethod
    def verify_events(events: list[dict[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {
            "verified": True,
            "event_count": len(events),
            "break_at_seq": None,
            "break_reason": None,
        }
        expected_prev = AuditLog.GENESIS_HASH
        for e in events:
            if e["prev_event_hash"] != expected_prev:
                result["verified"] = False
                result["break_at_seq"] = e["seq"]
                result["break_reason"] = "This entry does not point to the entry before it."
                return result
            try:
                created_at = datetime.fromisoformat(e["created_at"])
            except Exception:
                result["verified"] = False
                result["break_at_seq"] = e["seq"]
                result["break_reason"] = "This entry's content does not match its seal."
                return result
            ev = AuditEvent(
                trace_id=e["trace_id"],
                span_id=e["span_id"],
                actor=e["actor"],
                action=e["action"],
                outcome=e["outcome"],
                payload=e["payload"],
                created_at=created_at,
            )
            if _compute_hash(expected_prev, ev) != e["event_hash"]:
                result["verified"] = False
                result["break_at_seq"] = e["seq"]
                result["break_reason"] = "This entry's content does not match its seal."
                return result
            expected_prev = e["event_hash"]
        return result

    def verify_chain(self, trace_id: str | None = None) -> dict[str, Any]:
        events = self.list_events(trace_id=trace_id, after_seq=0, limit=1_000_000)
        return self.verify_events(events)


class PgAuthStore:
    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def _connect(self) -> Any:
        return connect_postgres_with_retry(_pg_url(self._url))

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT id, email, name, role, password_hash FROM users WHERE LOWER(email) = %s",
                (email.strip().lower(),),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "email": row[1],
            "name": row[2],
            "role": row[3],
            "password_hash": row[4],
        }

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT id, email, name, role, password_hash FROM users WHERE id = %s",
                (user_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "email": row[1],
            "name": row[2],
            "role": row[3],
            "password_hash": row[4],
        }

    def list_users(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, email, name, role, password_hash FROM users ORDER BY email ASC"
            ).fetchall()
        return [
            {
                "id": r[0],
                "email": r[1],
                "name": r[2],
                "role": r[3],
                "password_hash": r[4],
            }
            for r in rows
        ]

    def create_user(self, user: dict[str, Any]) -> dict[str, Any]:
        email = str(user.get("email", "")).strip().lower()
        if not email:
            raise ValueError("email is required")
        with self._connect() as con:
            exists = con.execute(
                "SELECT 1 FROM users WHERE LOWER(email) = %s",
                (email,),
            ).fetchone()
            if exists:
                raise ValueError(f"user already exists: {user['email']}")
            con.execute(
                "INSERT INTO users (id, email, name, role, password_hash) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    user["id"],
                    user["email"],
                    user["name"],
                    user["role"],
                    user["password_hash"],
                ),
            )
            con.commit()
        return dict(user)

    def update_password(self, email: str, password_hash: str) -> dict[str, Any] | None:
        key = email.strip().lower()
        with self._connect() as con:
            row = con.execute(
                "UPDATE users SET password_hash = %s WHERE LOWER(email) = %s "
                "RETURNING id, email, name, role, password_hash",
                (password_hash, key),
            ).fetchone()
            con.commit()
        if not row:
            return None
        return {
            "id": row[0],
            "email": row[1],
            "name": row[2],
            "role": row[3],
            "password_hash": row[4],
        }

    def create_session(
        self, sid_hash: str, user_id: str, csrf: str, created: float, expires: float
    ) -> None:
        with self._connect() as con:
            # Combine expired-session prune and insert into one round-trip.
            con.execute(
                "WITH pruned AS (DELETE FROM sessions WHERE expires < %s) "
                "INSERT INTO sessions (sid_hash, user_id, csrf, created, expires) "
                "VALUES (%s,%s,%s,%s,%s)",
                (time.time(), sid_hash, user_id, csrf, created, expires),
            )
            con.commit()

    def get_session(self, sid_hash: str) -> tuple[str, str, float] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT user_id, csrf, expires FROM sessions WHERE sid_hash = %s",
                (sid_hash,),
            ).fetchone()
        return (row[0], row[1], float(row[2])) if row else None

    def delete_session(self, sid_hash: str) -> None:
        with self._connect() as con:
            con.execute("DELETE FROM sessions WHERE sid_hash = %s", (sid_hash,))
            con.commit()

    def delete_user_sessions(self, user_id: str) -> int:
        with self._connect() as con:
            cur = con.execute("DELETE FROM sessions WHERE user_id = %s", (user_id,))
            con.commit()
            return int(cur.rowcount or 0)

    def append_user_action(self, record: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as con:
            con.execute("SELECT pg_advisory_xact_lock(hashtext('user_actions'))")
            row = con.execute(
                "SELECT payload->>'hash' FROM user_actions ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            prev = row[0] if (row and row[0]) else "GENESIS"
            body = {**record, "prev_hash": prev}
            body["hash"] = hashlib.sha256(_canon(body).encode("utf-8")).hexdigest()
            con.execute(
                "INSERT INTO user_actions (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                (body.get("run_id"), body.get("ts"), json.dumps(body, default=str)),
            )
            con.commit()
            return body

    def list_user_actions(self, run_id: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as con:
            if run_id is None:
                rows = con.execute("SELECT payload FROM user_actions ORDER BY seq ASC").fetchall()
            else:
                rows = con.execute(
                    "SELECT payload FROM user_actions WHERE run_id = %s ORDER BY seq ASC",
                    (run_id,),
                ).fetchall()
        return [dict(r[0]) if isinstance(r[0], dict) else json.loads(r[0]) for r in rows]


class PgEmbeddingStore:
    """pgvector-backed embedding cache and HNSW cosine similarity search."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def _connect(self) -> Any:
        return connect_postgres_with_retry(_pg_url(self._url))

    def get_cached(self, text_hash: str, model_alias: str) -> list[float] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT embedding::text FROM embeddings "
                "WHERE text_hash = %s AND model_alias = %s LIMIT 1",
                (text_hash, model_alias),
            ).fetchone()
        return _parse_vec(row[0]) if row else None

    def upsert(
        self,
        source_type: str,
        source_id: str,
        text_hash: str,
        embedding: list[float],
        model_alias: str,
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO embeddings (source_type, source_id, text_hash, embedding, model_alias)
                VALUES (%s, %s, %s, %s::vector, %s)
                ON CONFLICT (source_type, source_id, text_hash, model_alias) DO NOTHING
                """,
                (source_type, source_id, text_hash, _vec_literal(embedding), model_alias),
            )
            con.commit()

    def search_cosine(
        self,
        query_vec: list[float],
        *,
        model_alias: str,
        source_type: str | None = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        vl = _vec_literal(query_vec)
        with self._connect() as con:
            if source_type:
                rows = con.execute(
                    """
                    SELECT source_type, source_id, text_hash, model_alias,
                           1 - (embedding <=> %s::vector) AS score
                    FROM embeddings
                    WHERE model_alias = %s AND source_type = %s
                    ORDER BY embedding <=> %s::vector ASC
                    LIMIT %s
                    """,
                    (vl, model_alias, source_type, vl, top_k),
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT source_type, source_id, text_hash, model_alias,
                           1 - (embedding <=> %s::vector) AS score
                    FROM embeddings
                    WHERE model_alias = %s
                    ORDER BY embedding <=> %s::vector ASC
                    LIMIT %s
                    """,
                    (vl, model_alias, vl, top_k),
                ).fetchall()
        return [
            {
                "source_type": r[0],
                "source_id": r[1],
                "text_hash": r[2],
                "model_alias": r[3],
                "score": float(r[4]),
            }
            for r in rows
        ]

    def model_aliases_for_sources(
        self,
        source_type: str,
        source_ids: list[str],
    ) -> dict[str, int]:
        """Return {model_alias: count_of_matching_source_ids} present in pgvector."""
        if not source_ids:
            return {}
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT model_alias, COUNT(DISTINCT source_id)
                FROM embeddings
                WHERE source_type = %s AND source_id = ANY(%s)
                GROUP BY model_alias
                ORDER BY COUNT(DISTINCT source_id) DESC
                """,
                (source_type, source_ids),
            ).fetchall()
        return {str(r[0]): int(r[1]) for r in rows}


class PgPolicyStore:
    """Postgres-backed policy metadata + parse/forms cache (policies + policy_cache)."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def _connect(self) -> Any:
        return connect_postgres_with_retry(_pg_url(self._url))

    @staticmethod
    def _row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "sha256": str(row[0]),
            "short_sha": str(row[1]),
            "name": str(row[2]),
            "filename": str(row[3]),
            "version": int(row[4]),
            "status": str(row[5]),
            "uploaded_at": str(row[6]),
            "uploaded_by": str(row[7]),
            "page_count": int(row[8]) if row[8] is not None else None,
            "clause_count": int(row[9]) if row[9] is not None else None,
            "parsed_at": str(row[10]) if row[10] is not None else None,
            "embedding_backend": str(row[11]) if row[11] is not None else None,
            "error": str(row[12]) if row[12] is not None else None,
        }

    _SELECT_COLS = (
        "sha256, short_sha, name, filename, version, status, uploaded_at, "
        "uploaded_by, page_count, clause_count, parsed_at, embedding_backend, error"
    )

    def has_any(self) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM policies LIMIT 1").fetchone()
            return row is not None

    def get(self, sha256: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies "
                "WHERE sha256 = %s OR short_sha = %s LIMIT 1",
                (sha256, sha256),
            ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def get_active(self) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies "
                "WHERE status = 'active' ORDER BY version DESC LIMIT 1"
            ).fetchone()
        return self._row_to_dict(row) if row is not None else None

    def list_active(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies "
                "WHERE status = 'active' ORDER BY version DESC"
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def list_policies(self) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies ORDER BY version DESC"
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def register(
        self,
        *,
        sha256: str,
        name: str,
        filename: str,
        uploaded_by: str,
        make_active: bool = True,
        uploaded_at: str | None = None,
    ) -> tuple[dict[str, Any], bool]:
        ts = uploaded_at or datetime.now(UTC).isoformat()
        with self._connect() as con:
            con.execute("SELECT pg_advisory_xact_lock(hashtext('policies'))")
            existing = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies WHERE sha256 = %s",
                (sha256,),
            ).fetchone()
            if existing is not None:
                entry = self._row_to_dict(existing)
                if make_active and entry["status"] != "active":
                    con.execute(
                        "UPDATE policies SET status = 'active' WHERE sha256 = %s", (sha256,)
                    )
                    con.commit()
                    row = con.execute(
                        f"SELECT {self._SELECT_COLS} FROM policies WHERE sha256 = %s",
                        (sha256,),
                    ).fetchone()
                    return self._row_to_dict(row), False
                return entry, False

            max_ver = con.execute("SELECT COALESCE(MAX(version), 0) FROM policies").fetchone()[0]
            version = int(max_ver) + 1
            status = "active" if make_active else "superseded"
            con.execute(
                """
                INSERT INTO policies
                (sha256, short_sha, name, filename, version, status, uploaded_at, uploaded_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    sha256,
                    sha256[:12],
                    name.strip() or filename,
                    filename,
                    version,
                    status,
                    ts,
                    uploaded_by,
                ),
            )
            con.commit()
            row = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies WHERE sha256 = %s",
                (sha256,),
            ).fetchone()
            return self._row_to_dict(row), True

    def save_parse(
        self,
        sha256: str,
        *,
        page_count: int,
        clause_count: int,
        record_json: str,
        clauses_json: str,
        embedding_backend: str | None = None,
        parsed_at: str | None = None,
    ) -> None:
        ts = parsed_at or datetime.now(UTC).isoformat()
        clean_record = record_json.replace("\\u0000", "").replace("\x00", "")
        clean_clauses = clauses_json.replace("\\u0000", "").replace("\x00", "")
        with self._connect() as con:
            con.execute(
                """
                UPDATE policies
                SET page_count = %s, clause_count = %s, parsed_at = %s,
                    embedding_backend = COALESCE(%s, embedding_backend), error = NULL,
                    status = CASE WHEN status = 'withdrawn' THEN status ELSE 'active' END
                WHERE sha256 = %s
                """,
                (page_count, clause_count, ts, embedding_backend, sha256),
            )
            con.execute(
                """
                INSERT INTO policy_cache (sha256, record_json, clauses_json, updated_at)
                VALUES (%s, %s::jsonb, %s::jsonb, now())
                ON CONFLICT (sha256) DO UPDATE
                SET record_json = EXCLUDED.record_json,
                    clauses_json = EXCLUDED.clauses_json,
                    updated_at = now()
                """,
                (sha256, clean_record, clean_clauses),
            )
            con.commit()

    def has_parse(self, sha256: str) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM policy_cache "
                "WHERE sha256 = %s AND record_json IS NOT NULL AND clauses_json IS NOT NULL",
                (sha256,),
            ).fetchone()
        return row is not None

    def load_parse(self, sha256: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT record_json, clauses_json FROM policy_cache WHERE sha256 = %s",
                (sha256,),
            ).fetchone()
        if row is None or row[0] is None or row[1] is None:
            return None
        rec = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        reg = row[1] if isinstance(row[1], dict) else json.loads(row[1])
        return rec, reg

    def save_forms(self, sha256: str, forms_payload: dict[str, Any]) -> None:
        raw = (
            json.dumps(forms_payload, ensure_ascii=False)
            .replace("\\u0000", "")
            .replace("\x00", "")
        )
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO policy_cache (sha256, forms_json, updated_at)
                VALUES (%s, %s::jsonb, now())
                ON CONFLICT (sha256) DO UPDATE
                SET forms_json = EXCLUDED.forms_json,
                    updated_at = now()
                """,
                (sha256, raw),
            )
            con.commit()

    def load_forms(self, sha256: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT forms_json FROM policy_cache WHERE sha256 = %s",
                (sha256,),
            ).fetchone()
        if row is None or row[0] is None:
            return None
        return row[0] if isinstance(row[0], dict) else json.loads(row[0])

    def mark_parse_error(self, sha256: str, error: str) -> None:
        with self._connect() as con:
            con.execute(
                "UPDATE policies SET error = %s WHERE sha256 = %s",
                (error[:500], sha256),
            )
            con.commit()

    def delete(self, sha256: str) -> None:
        # policy_cache rows go with it (ON DELETE CASCADE).
        with self._connect() as con:
            con.execute("DELETE FROM policies WHERE sha256 = %s", (sha256,))
            con.commit()

    def clear_parse_error(self, sha256: str) -> None:
        with self._connect() as con:
            con.execute("UPDATE policies SET error = NULL WHERE sha256 = %s", (sha256,))
            con.commit()

    def withdraw(self, sha256: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies "
                "WHERE sha256 = %s OR short_sha = %s LIMIT 1",
                (sha256, sha256),
            ).fetchone()
            if row is None:
                return None
            full_sha = str(row[0])
            con.execute(
                "UPDATE policies SET status = 'withdrawn' WHERE sha256 = %s",
                (full_sha,),
            )
            con.commit()
            updated = con.execute(
                f"SELECT {self._SELECT_COLS} FROM policies WHERE sha256 = %s",
                (full_sha,),
            ).fetchone()
        return self._row_to_dict(updated) if updated is not None else None
