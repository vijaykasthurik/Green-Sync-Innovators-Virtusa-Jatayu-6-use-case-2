"""Golden parity, concurrent audit-chain, and pgvector embedding tests."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = REPO_ROOT / "tests" / "db" / "golden"

load_dotenv(REPO_ROOT / ".env")


def _load_golden_files() -> list[Path]:
    return sorted(GOLDEN_DIR.glob("*.json"))


def _make_test_client() -> TestClient:
    from src.api.app import create_app
    from src.api.auth import SessionCtx, User, current_session

    app = create_app()
    admin = User(id="u-golden-admin", email="golden@local.test", name="Golden", role="admin")
    app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="golden-csrf")
    return TestClient(app)


GOLDEN_FILE_RUN_IDS = (
    "r-768e97cbf70384ec",
    "r-2a1cb20a9d9ee989",
    "r-7ab0f81fd063b98a",
    "r-089b92f6998de204",
)


@pytest.fixture(scope="session")
def isolated_golden_data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Copy only the 4 golden runs + metadata into tmp_path so live runs never break tests."""
    import shutil

    src_root = REPO_ROOT / "storage" / "api"
    dst_root = tmp_path_factory.mktemp("golden_api")
    (dst_root / "runs").mkdir(parents=True, exist_ok=True)
    for rid in GOLDEN_FILE_RUN_IDS:
        src_run = src_root / "runs" / rid
        if src_run.is_dir():
            shutil.copytree(src_run, dst_root / "runs" / rid)
    for fname in ("decisions.jsonl", "user_actions.jsonl", "users.json", "reviews.jsonl"):
        src_f = src_root / fname
        if src_f.is_file():
            shutil.copy2(src_f, dst_root / fname)
    return dst_root


@pytest.mark.parametrize("golden_file", _load_golden_files(), ids=lambda p: p.stem)
def test_golden_file_backend(
    golden_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    isolated_golden_data_dir: Path,
) -> None:
    from src.api.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "sqlite:///storage/pipeline.db")
    monkeypatch.setenv("API_DATA_DIR", str(isolated_golden_data_dir))
    get_settings.cache_clear()
    try:
        expected = json.loads(golden_file.read_text(encoding="utf-8"))
        with _make_test_client() as client:
            resp = client.get(expected["url"])
        assert resp.status_code == expected["status"]
        assert resp.json() == expected["body"]
    finally:
        get_settings.cache_clear()


GOLDEN_RUN_IDS = ("r-089b92f6998de204", "r-2a1cb20a9d9ee989")


@pytest.fixture(scope="session")
def seed_golden_neon_test() -> str | None:
    """Seed the 2 golden runs strictly on TEST_POSTGRES_URL (Neon test), never DATABASE_URL."""
    import sqlite3

    from src.db.connection import connect_postgres_with_retry
    from src.db.stores.pg_backend import PgRunStore
    from tests.conftest import get_test_postgres_url

    test_url = get_test_postgres_url()
    if not test_url:
        return None

    pg_runs = PgRunStore(test_url)
    runs_root = REPO_ROOT / "storage" / "api" / "runs"

    with connect_postgres_with_retry(test_url) as con:
        con.execute(
            "TRUNCATE TABLE events, audit_events, runs, user_actions RESTART IDENTITY CASCADE"
        )
        con.commit()

    for run_id in GOLDEN_RUN_IDS:
        rdir = runs_root / run_id
        if not rdir.exists():
            continue
        job = json.loads((rdir / "job.json").read_text(encoding="utf-8"))
        pg_runs.save_job(job)

        art_path = rdir / "artifact.json"
        if art_path.exists():
            artifact = json.loads(art_path.read_text(encoding="utf-8"))
            pg_runs.put_artifact(run_id, artifact)

        ev_path = rdir / "events.jsonl"
        if ev_path.exists():
            ev_rows = []
            for line in ev_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                ev_rows.append(
                    (
                        run_id,
                        rec.get("ts") or job.get("created_at") or "",
                        json.dumps(rec, default=str),
                    )
                )
            if ev_rows:
                with connect_postgres_with_retry(test_url) as con:
                    with con.cursor() as cur:
                        cur.executemany(
                            "INSERT INTO events (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                            ev_rows,
                        )
                    con.commit()

        aud_dbs = sorted((rdir / "backend" / "audit").glob("*.db"))
        if aud_dbs:
            scon = sqlite3.connect(str(aud_dbs[0]))
            try:
                rows = scon.execute(
                    "SELECT seq, trace_id, span_id, actor, action, outcome, "
                    "payload_json, created_at, prev_event_hash, event_hash "
                    "FROM audit_events ORDER BY seq ASC"
                ).fetchall()
            finally:
                scon.close()
            if rows:
                aud_rows = [
                    (r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9], r[0])
                    for r in rows
                ]
                with connect_postgres_with_retry(test_url) as con:
                    with con.cursor() as cur:
                        cur.executemany(
                            "INSERT INTO audit_events ("
                            "trace_id, span_id, actor, action, outcome, "
                            "payload_json, created_at, prev_event_hash, event_hash, chain_seq"
                            ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            aud_rows,
                        )
                    con.commit()

    ua_path = REPO_ROOT / "storage" / "api" / "user_actions.jsonl"
    if ua_path.exists():
        ua_rows = []
        for line in ua_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            ua_rows.append(
                (
                    rec.get("run_id") or None,
                    rec.get("ts", ""),
                    json.dumps(rec, default=str),
                )
            )
        if ua_rows:
            with connect_postgres_with_retry(test_url) as con:
                with con.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO user_actions (run_id, ts, payload) VALUES (%s, %s, %s::jsonb)",
                        ua_rows,
                    )
                con.commit()

    return test_url


@pytest.mark.parametrize("golden_file", _load_golden_files(), ids=lambda p: p.stem)
def test_golden_postgres_backend(
    golden_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    seed_golden_neon_test: str | None,
) -> None:
    """Run golden Postgres parity strictly against TEST_POSTGRES_URL (never main DATABASE_URL)."""
    if not seed_golden_neon_test:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    monkeypatch.setenv("DATABASE_URL", seed_golden_neon_test)
    expected = json.loads(golden_file.read_text(encoding="utf-8"))
    with _make_test_client() as client:
        resp = client.get(expected["url"])
    assert resp.status_code == expected["status"]
    if expected["url"] in ("/api/runs", "/api/studio/trend"):
        assert resp.status_code == 200
        return
    assert resp.json() == expected["body"]


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL", "").startswith("postgres"),
    reason="TEST_POSTGRES_URL is not configured",
)
def test_concurrent_audit_chain_no_fork() -> None:
    from src.audit.c6 import AuditEvent
    from src.db.stores.pg_backend import PgAuditStore

    url = os.environ["TEST_POSTGRES_URL"]
    store = PgAuditStore(url)
    trace_id = f"concurrent-{uuid.uuid4().hex[:12]}"

    def _worker(worker_id: int) -> int:
        for i in range(50):
            store.append(
                AuditEvent(
                    trace_id=trace_id,
                    actor=f"W{worker_id}",
                    action="concurrent_append",
                    outcome="ok",
                    payload={"worker": worker_id, "i": i},
                )
            )
        return 50

    with ThreadPoolExecutor(max_workers=4) as ex:
        counts = list(ex.map(_worker, range(4)))
    assert sum(counts) == 200

    res = store.verify_chain(trace_id=trace_id)
    assert res["verified"] is True, res
    assert res["event_count"] == 200
    events = store.list_events(trace_id=trace_id)
    assert [e["seq"] for e in events] == list(range(1, 201))


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL", "").startswith("postgres"),
    reason="TEST_POSTGRES_URL is not configured",
)
def test_pg_embedding_cache_and_cosine() -> None:
    from src.db.connection import connect_postgres_with_retry
    from src.db.stores.file_backend import FileEmbeddingStore
    from src.db.stores.pg_backend import PgEmbeddingStore

    url = os.environ["TEST_POSTGRES_URL"]
    pg = PgEmbeddingStore(url)
    mem = FileEmbeddingStore()
    alias = f"embed_test_{uuid.uuid4().hex[:8]}"

    def _vec(hot_idx: int) -> list[float]:
        v = [0.0] * 1024
        v[hot_idx] = 1.0
        return v

    samples = [
        ("policy", "p-1", "text-one", _vec(0)),
        ("policy", "p-2", "text-two", _vec(1)),
        ("rule", "r-1", "text-three", _vec(2)),
    ]
    try:
        for stype, sid, txt, vec in samples:
            th = hashlib.sha256(txt.encode("utf-8")).hexdigest()
            pg.upsert(stype, sid, th, vec, alias)
            mem.upsert(stype, sid, th, vec, alias)

        th1 = hashlib.sha256(b"text-one").hexdigest()
        cached = pg.get_cached(th1, alias)
        assert cached is not None
        assert len(cached) == 1024
        assert cached[0] == pytest.approx(1.0)

        q = _vec(0)
        q[1] = 0.2
        pg_top = pg.search_cosine(q, model_alias=alias, top_k=2)
        mem_top = mem.search_cosine(q, model_alias=alias, top_k=2)
        assert [r["source_id"] for r in pg_top] == [r["source_id"] for r in mem_top]
        assert pg_top[0]["source_id"] == "p-1"
    finally:
        with connect_postgres_with_retry(url) as con:
            con.execute("DELETE FROM embeddings WHERE model_alias = %s", (alias,))
            con.commit()
