"""Live Postgres tests on vincara_test for items 3, 4, 7, 8, and 9.

Never writes to ``vincara``.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from tests.conftest import get_test_postgres_url

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _require_test_pg() -> str:
    url = get_test_postgres_url()
    if not url:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    import psycopg

    with psycopg.connect(url, connect_timeout=15) as con:
        db = con.execute("SELECT current_database()").fetchone()[0]
    assert db != "vincara", f"Refusing to run against {db}"
    return url


def test_pg_chained_logs_append_only_and_verify() -> None:
    import psycopg

    from src.db.stores.pg_logs import PgChainedLog

    url = _require_test_pg()
    with psycopg.connect(url, connect_timeout=15) as con:
        con.execute("TRUNCATE TABLE decisions, reviews, user_actions RESTART IDENTITY CASCADE")
        con.commit()

    for table in ("decisions", "reviews", "user_actions"):
        log = PgChainedLog(table, url)
        log.append({"run_id": "r-test-1", "ts": "2026-12-28T00:00:00+00:00", "n": 1})
        log.append({"run_id": "r-test-1", "ts": "2026-12-28T00:00:01+00:00", "n": 2})
        items = list(log.iter_raw())
        assert len(items) == 2
        assert items[1]["prev_hash"] == items[0]["hash"]
        assert log.verify() == (True, None)

        with psycopg.connect(url, connect_timeout=15) as con:
            with pytest.raises(psycopg.errors.RaiseException):
                with con.transaction():
                    con.execute(f"DELETE FROM {table}")
            with pytest.raises(psycopg.errors.RaiseException):
                with con.transaction():
                    con.execute(f"UPDATE {table} SET run_id = 'tampered'")


def test_pg_blobs_roundtrip_and_run_document_without_local_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from src.api import jobs
    from src.api.app import create_app
    from src.api.auth import SessionCtx, User, current_session
    from src.api.config import get_settings
    from src.db.stores.pg_blobs import get_blob, has_blob, put_blob, run_pdf_key

    url = _require_test_pg()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path / "api"))
    monkeypatch.setenv("ENV", "production")
    get_settings.cache_clear()
    try:
        rid = f"r-{uuid.uuid4().hex[:16]}"
        sample_pdf = b"%PDF-1.4\n%test blob pdf\n%%EOF\n"
        key = run_pdf_key(rid)
        assert put_blob(key, sample_pdf, content_type="application/pdf", url=url) is True
        assert has_blob(key, url=url) is True
        assert get_blob(key, url=url) == sample_pdf

        jobs.save_job(
            {
                "run_id": rid,
                "owner": jobs.owner_id(),
                "pdf_object_key": key,
                "display_name": "blob-test.pdf",
                "status": "succeeded",
                "created_by": "u-admin",
                "created_at": jobs.now_iso(),
            }
        )
        # Ensure local upload.pdf does NOT exist; endpoint must materialize from Postgres
        assert not (tmp_path / "api" / "runs" / rid / "upload.pdf").exists()
        app = create_app()
        admin = User(id="u-admin", email="a@test.local", name="Admin", role="admin")
        app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="c")
        with TestClient(app) as client:
            resp = client.get(f"/api/runs/{rid}/document")
            # Item 8: ENV=production must NOT seed demo_users.db
            assert not (tmp_path / "api" / "demo_users.db").exists()
        assert resp.status_code == 200
        assert resp.content == sample_pdf
    finally:
        get_settings.cache_clear()


def test_legacy_ownerless_job_claimed_on_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    import psycopg

    from src.api import jobs

    url = _require_test_pg()
    monkeypatch.setenv("DATABASE_URL", url)
    rid = f"r-{uuid.uuid4().hex[:16]}"
    try:
        jobs.save_job(
            {
                "run_id": rid,
                "display_name": "legacy.pdf",
                "status": "queued",
                "created_at": jobs.now_iso(),
                "queued_at": jobs.now_iso(),
            }
        )
        found = jobs.list_non_terminal_jobs(owner=jobs.owner_id())
        assert any(j["run_id"] == rid for j in found)
        assert jobs._is_owned(next(j for j in found if j["run_id"] == rid)) is True
    finally:
        with psycopg.connect(url, connect_timeout=15) as con:
            con.execute("DELETE FROM runs WHERE run_id = %s", (rid,))
            con.commit()


def test_reference_uses_pg_cache_without_pdf_and_surfaces_unloadable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import psycopg

    from src.api import reference
    from src.api.config import get_settings
    from src.db.stores.pg_backend import PgPolicyStore

    url = _require_test_pg()
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path / "api_ref"))
    get_settings.cache_clear()
    good_sha = "a" * 64
    bad_sha = "b" * 64
    try:
        pstore = PgPolicyStore(url)
        pstore.register(
            sha256=good_sha,
            name="Good PG Policy",
            filename="good.pdf",
            uploaded_by="test",
            make_active=True,
        )
        pstore.save_parse(
            good_sha,
            page_count=2,
            clause_count=1,
            record_json='{"document_id":"POLICY-good","page_count":2}',
            clauses_json='{"document_id":"POLICY-good","clauses":[],"full_text":""}',
        )
        pstore.register(
            sha256=bad_sha,
            name="Broken Active Policy",
            filename="broken.pdf",
            uploaded_by="test",
            make_active=True,
        )
        pstore.mark_parse_error(bad_sha, "parse failed")

        # No policy.pdf files exist anywhere in tmp_path
        active = reference.all_active_policies()
        assert any(e.sha256 == good_sha for e, _ in active)
        assert all(e.sha256 != bad_sha for e, _ in active)

        ref = reference.reference([])
        broken_items = [
            it for it in ref.items if it.kind == "policy" and "Broken Active Policy" in it.name
        ]
        assert len(broken_items) == 1
        assert broken_items[0].available is False
        assert "parse failed" in (broken_items[0].unavailable_reason or "")
    finally:
        with psycopg.connect(url, connect_timeout=15) as con:
            con.execute("DELETE FROM policy_cache WHERE sha256 IN (%s, %s)", (good_sha, bad_sha))
            con.execute("DELETE FROM policies WHERE sha256 IN (%s, %s)", (good_sha, bad_sha))
            con.commit()
        get_settings.cache_clear()
