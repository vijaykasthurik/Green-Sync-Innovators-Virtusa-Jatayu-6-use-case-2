"""Cache correctness tests for Postgres stores (runs strictly on TEST_POSTGRES_URL)."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest
from dotenv import load_dotenv

from tests.conftest import get_test_postgres_url

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _pg_url() -> str:
    url = get_test_postgres_url()
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    return url


def test_non_terminal_job_and_none_artifact_not_cached() -> None:
    from src.db.connection import connect_postgres_with_retry
    from src.db.stores.pg_backend import PgRunStore

    url = _pg_url()
    store = PgRunStore(url)
    rid = f"r-cache-{uuid.uuid4().hex[:10]}"
    try:
        store.save_job({"run_id": rid, "status": "running", "display_name": "t.pdf"})
        assert store.get_job(rid)["status"] == "running"
        assert store.get_artifact(rid) is None

        # Simulate another worker process finishing the run directly in Postgres.
        with connect_postgres_with_retry(url) as con:
            con.execute(
                "UPDATE runs SET status = 'succeeded', "
                "job_meta = jsonb_set(job_meta, '{status}', '\"succeeded\"'), "
                "artifact = '{\"findings\": []}'::jsonb WHERE run_id = %s",
                (rid,),
            )
            con.commit()

        assert store.get_job(rid)["status"] == "succeeded"
        assert store.get_artifact(rid) == {"findings": []}
    finally:
        with connect_postgres_with_retry(url) as con:
            con.execute("DELETE FROM runs WHERE run_id = %s", (rid,))
            con.commit()


def test_logout_and_role_change_apply_immediately_across_workers() -> None:
    from src.db.connection import connect_postgres_with_retry
    from src.db.stores.pg_backend import PgAuthStore

    url = _pg_url()
    worker_a = PgAuthStore(url)
    worker_b = PgAuthStore(url)
    uid = f"u-cache-{uuid.uuid4().hex[:8]}"
    email = f"{uid}@test.local"
    sid = f"sid-{uuid.uuid4().hex}"
    now = time.time()
    try:
        worker_a.create_user(
            {
                "id": uid,
                "email": email,
                "name": "Cache Test",
                "role": "analyst",
                "password_hash": "h",
            }
        )
        worker_a.create_session(sid, uid, "csrf", now, now + 3600)
        assert worker_b.get_session(sid) is not None
        assert worker_b.get_user_by_id(uid)["role"] == "analyst"

        # Logout on worker_a must be visible immediately on worker_b.
        worker_a.delete_session(sid)
        assert worker_b.get_session(sid) is None

        # Role change in DB must apply immediately on worker_b (no TTL cache).
        with connect_postgres_with_retry(url) as con:
            con.execute("UPDATE users SET role = 'viewer' WHERE id = %s", (uid,))
            con.commit()
        assert worker_b.get_user_by_id(uid)["role"] == "viewer"
    finally:
        with connect_postgres_with_retry(url) as con:
            con.execute("DELETE FROM sessions WHERE user_id = %s", (uid,))
            con.execute("DELETE FROM users WHERE id = %s", (uid,))
            con.commit()
