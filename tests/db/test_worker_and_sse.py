"""Tests for Bug 1 (worker loads job from store) and Bug 2 (SSE reads from active store)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def test_worker_load_job_reads_from_file_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///storage/pipeline.db")
    rdir = tmp_path / "r-0000000000000001"
    rdir.mkdir()
    (rdir / "job.json").write_text(
        json.dumps({"run_id": rdir.name, "status": "queued"}), encoding="utf-8"
    )

    from src.api.worker import _load_job_for_worker

    job = _load_job_for_worker(rdir)
    assert job["run_id"] == rdir.name
    assert job["status"] == "queued"


def test_worker_load_job_reads_from_postgres_without_job_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.conftest import get_test_postgres_url

    test_url = get_test_postgres_url()
    if not test_url:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    monkeypatch.setenv("DATABASE_URL", test_url)
    from src.db.stores import get_stores

    rid = "r-0000000000000002"
    get_stores().runs.save_job({"run_id": rid, "status": "failed", "display_name": "test.pdf"})
    rdir = tmp_path / rid
    rdir.mkdir()
    assert not (rdir / "job.json").exists()

    from src.api.worker import _load_job_for_worker

    job = _load_job_for_worker(rdir)
    assert job["run_id"] == rid
    assert job["status"] == "failed"


def _parse_sse(text: str) -> list[dict]:
    out = []
    cur_data: list[str] = []
    cur_event = None
    cur_id = None
    for line in text.splitlines():
        if line.startswith("id:"):
            cur_id = line[3:].strip()
        elif line.startswith("event:"):
            cur_event = line[6:].strip()
        elif line.startswith("data:"):
            cur_data.append(line[5:].strip())
        elif line == "":
            if cur_data:
                out.append(
                    {"id": cur_id, "event": cur_event, "data": json.loads("\n".join(cur_data))}
                )
            cur_data = []
            cur_event = None
            cur_id = None
    return out


def test_sse_streams_failed_run_and_honours_last_event_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.conftest import get_test_postgres_url

    test_url = get_test_postgres_url()
    if not test_url:
        pytest.skip("TEST_POSTGRES_URL is not configured or points at main")
    monkeypatch.setenv("DATABASE_URL", test_url)
    from src.api.app import create_app
    from src.api.auth import SessionCtx, User, current_session
    from src.db.connection import connect_postgres_with_retry
    from src.db.stores import get_stores

    rid = "r-0000000000000003"
    stores = get_stores()
    job = {"run_id": rid, "status": "failed", "display_name": "sse.pdf", "events_seq": 0}
    with connect_postgres_with_retry(test_url) as con:
        con.execute("DELETE FROM events WHERE run_id = %s", (rid,))
        con.commit()
    stores.runs.save_job(job)
    stores.runs.append_events(
        job,
        [
            {"kind": "run_queued", "status": "info", "message": "queued"},
            {"kind": "run_started", "status": "started", "message": "started"},
            {"kind": "run_failed", "status": "failed", "message": "failed"},
        ],
    )
    stores.runs.save_job(job)

    app = create_app()
    user = User(id="u-sse", email="sse@test.local", name="SSE", role="analyst")
    app.dependency_overrides[current_session] = lambda: SessionCtx(user=user, csrf="c")

    with TestClient(app) as client:
        r_all = client.get(f"/api/runs/{rid}/events")
        assert r_all.status_code == 200
        evs = _parse_sse(r_all.text)
        ui = [e for e in evs if e["event"] == "ui"]
        assert [e["data"]["kind"] for e in ui] == ["run_queued", "run_started", "run_failed"]
        assert evs[-1]["event"] == "end"

        # Last-Event-ID = 1 must return only seq 2 and 3 (no duplicates)
        r_res = client.get(f"/api/runs/{rid}/events", headers={"Last-Event-ID": "1"})
        assert r_res.status_code == 200
        evs_res = _parse_sse(r_res.text)
        ui_res = [e for e in evs_res if e["event"] == "ui"]
        assert [e["data"]["seq"] for e in ui_res] == [2, 3]
        assert [e["data"]["kind"] for e in ui_res] == ["run_started", "run_failed"]
