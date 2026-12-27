"""Tests for Fault 1: worker claim scoping and portable Postgres job_meta paths."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.api import jobs, worker
from src.api.config import REPO_ROOT
from src.db.stores.pg_backend import _dehydrate_job, _hydrate_job


def test_supervisor_ignores_foreign_queued_and_active_jobs() -> None:
    foreign_queued = {
        "run_id": "r-foreign1",
        "status": "queued",
        "owner_instance": "other-container:/app",
        "owner_root": "/app",
        "worker_config": {"repo_root": "/app"},
    }
    foreign_active = {
        "run_id": "r-foreign2",
        "status": "running",
        "claimed_by": "other-container:/app",
        "claimed_root": "/app",
        "worker_config": {"repo_root": "/app"},
    }
    own_queued = {
        "run_id": "r-own1",
        "status": "queued",
        "owner_instance": jobs.instance_id(),
        "owner_root": str(REPO_ROOT),
        "worker_config": {"repo_root": str(REPO_ROOT)},
    }
    assert jobs._can_claim_queued(foreign_queued) is False
    assert jobs._owns_active(foreign_active) is False
    assert jobs._can_claim_queued(own_queued) is True


def test_pg_job_dehydrate_removes_absolute_repo_root_and_hydrates_locally() -> None:
    rules_path = REPO_ROOT / "storage" / "api" / "runs" / "r-1" / "live_rules.json"
    job = {
        "run_id": "r-1",
        "status": "queued",
        "owner_root": str(REPO_ROOT),
        "worker_config": {
            "repo_root": str(REPO_ROOT),
            "rules": str(rules_path),
            "profile": str(REPO_ROOT / "data" / "demo" / "bank_profile.json"),
            "policy_pdfs": [
                str(REPO_ROOT / "storage" / "api" / "policy_store" / "abc" / "policy.pdf")
            ],
        },
    }
    stored = _dehydrate_job(job)
    assert stored["worker_config"]["repo_root"] is None
    assert stored["worker_config"]["rules"] == "storage/api/runs/r-1/live_rules.json"
    assert stored["worker_config"]["profile"] == "data/demo/bank_profile.json"
    assert stored["worker_config"]["policy_pdfs"] == ["storage/api/policy_store/abc/policy.pdf"]

    hydrated = _hydrate_job(stored)
    assert Path(hydrated["worker_config"]["rules"]) == rules_path
    assert hydrated["worker_config"]["repo_root"] == str(REPO_ROOT)


def test_worker_fails_loudly_when_repo_root_missing(tmp_path: Path, monkeypatch) -> None:
    run_dir = tmp_path / "r-missing"
    run_dir.mkdir()
    monkeypatch.setattr(
        worker,
        "_load_job_for_worker",
        lambda root: {
            "run_id": "r-missing",
            "worker_config": {
                "repo_root": str(tmp_path / "nonexistent_repo_root"),
                "llm_cache_dir": "storage/llm_cache",
                "ocr_cache_dir": "storage/ocr_cache",
                "ingestion_db": "storage/pipeline.db",
            },
        },
    )
    with pytest.raises(FileNotFoundError):
        worker.main(str(run_dir))


def test_unowned_queued_and_unclaimed_active_scoping(
    monkeypatch: pytest.MonkeyPatch, caplog
) -> None:
    unowned = {"run_id": "r-unowned", "status": "queued", "worker_config": {}}
    unclaimed_active = {
        "run_id": "r-unclaimed-active",
        "status": "starting",
        "owner_instance": jobs.instance_id(),
        "owner_root": str(REPO_ROOT),
    }

    monkeypatch.setattr("src.db.connection.is_postgres", lambda url=None: True)
    with caplog.at_level("WARNING", logger="api.jobs"):
        assert jobs._can_claim_queued(unowned) is False
    assert any("unowned" in rec.message for rec in caplog.records)
    assert jobs._owns_active(unclaimed_active) is False

    caplog.clear()
    monkeypatch.setattr("src.db.connection.is_postgres", lambda url=None: False)
    with caplog.at_level("INFO", logger="api.jobs"):
        assert jobs._can_claim_queued(unowned) is True
    assert any("claiming unowned local queued job" in rec.message for rec in caplog.records)


def test_failed_run_preserves_error_type_and_stage(tmp_path: Path, monkeypatch) -> None:
    from src.api.config import get_settings
    from src.api.storage import RunPaths

    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path / "api"))
    get_settings.cache_clear()
    try:
        sup = jobs.Supervisor()
        rid1 = "r-1111111111111111"
        job1 = {
            "run_id": rid1,
            "status": "running",
            "last_phase": "running",
            "events_seq": 0,
        }
        RunPaths(rid1).root.mkdir(parents=True, exist_ok=True)
        sup._finish(
            job1,
            {
                "status": "failed",
                "message": "The check stopped.",
                "error_type": "FileNotFoundError",
                "function": "run_end_to_end",
                "error": "missing file.pdf",
            },
        )
        assert job1["error"]["error_type"] == "FileNotFoundError"
        assert job1["error"]["function"] == "run_end_to_end"
        evs1 = jobs.read_events(rid1)
        assert "FileNotFoundError · run_end_to_end" in evs1[-1]["message"]

        rid2 = "r-2222222222222222"
        job2 = {
            "run_id": rid2,
            "status": "starting",
            "last_phase": "loading",
            "events_seq": 0,
            "pid": 999999,
        }
        paths2 = RunPaths(rid2)
        paths2.root.mkdir(parents=True, exist_ok=True)
        paths2.worker_log.write_text(
            'Traceback (most recent call last):\n'
            '  File "src/docintel/api.py", line 10, in load_ocria\n'
            "RuntimeError: ORT mismatch\n",
            encoding="utf-8",
        )
        err_type, err_func, err_detail = jobs._extract_worker_failure(paths2, job2)
        assert err_type == "RuntimeError"
        assert err_func == "load_ocria"
        assert "ORT mismatch" in err_detail
        sup._fail(
            job2,
            "The check stopped unexpectedly.",
            technical=err_detail,
            error_type=err_type,
            function=err_func,
        )
        evs2 = jobs.read_events(rid2)
        assert "RuntimeError · load_ocria" in evs2[-1]["message"]
    finally:
        get_settings.cache_clear()
