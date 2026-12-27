"""Tests for per-instance job ownership scoping (Step A)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.api import jobs as api_jobs


def test_recover_ignores_other_instance_running_job(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("API_INSTANCE_ID", "cloud-run-rev-1")
    monkeypatch.setattr(
        api_jobs,
        "get_settings",
        lambda: SimpleNamespace(data_dir=tmp_path, runs_dir=tmp_path / "runs", concurrency=1),
    )
    failed: list[str] = []
    foreign = {"run_id": "r-1111111111111111", "status": "running", "pid": 999999, "owner": "laptop-b"}
    mine = {"run_id": "r-2222222222222222", "status": "running", "pid": 999998, "owner": "cloud-run-rev-1"}
    monkeypatch.setattr(api_jobs, "list_non_terminal_jobs", lambda owner=None: [foreign, mine])
    monkeypatch.setattr(api_jobs, "_pid_alive", lambda pid: False)

    sup = api_jobs.Supervisor()
    monkeypatch.setattr(sup, "_fail", lambda j, *a, **kw: failed.append(j["run_id"]))
    sup._recover()

    assert failed == ["r-2222222222222222"]


def test_tick_never_launches_or_pumps_other_instance_job(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("API_INSTANCE_ID", "cloud-run-rev-1")
    monkeypatch.setattr(
        api_jobs,
        "get_settings",
        lambda: SimpleNamespace(data_dir=tmp_path, runs_dir=tmp_path / "runs", concurrency=1),
    )
    foreign_q = {"run_id": "r-aaaaaaaaaaaaaaaa", "status": "queued", "owner": "laptop-b"}
    foreign_a = {"run_id": "r-bbbbbbbbbbbbbbbb", "status": "running", "owner": "laptop-b"}
    launched: list[str] = []
    pumped: list[str] = []

    monkeypatch.setattr(
        api_jobs,
        "list_non_terminal_jobs",
        lambda owner=None: [j for j in (foreign_q, foreign_a) if owner is None or j["owner"] == owner],
    )

    sup = api_jobs.Supervisor()
    monkeypatch.setattr(sup, "_launch", lambda j: launched.append(j["run_id"]))
    monkeypatch.setattr(sup, "_pump", lambda j: pumped.append(j["run_id"]))

    busy = sup.tick()

    assert busy is False
    assert launched == []
    assert pumped == []


def test_tick_launches_own_queued_job(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("API_INSTANCE_ID", "cloud-run-rev-1")
    monkeypatch.setattr(
        api_jobs,
        "get_settings",
        lambda: SimpleNamespace(data_dir=tmp_path, runs_dir=tmp_path / "runs", concurrency=1),
    )
    mine_q = {"run_id": "r-cccccccccccccccc", "status": "queued", "owner": "cloud-run-rev-1", "queued_at": "2026-01-01T00:00:00Z"}
    launched: list[str] = []

    monkeypatch.setattr(
        api_jobs,
        "list_non_terminal_jobs",
        lambda owner=None: [j for j in (mine_q,) if owner is None or j["owner"] == owner],
    )

    sup = api_jobs.Supervisor()
    monkeypatch.setattr(sup, "_launch", lambda j: launched.append(j["run_id"]))

    busy = sup.tick()

    assert busy is True
    assert launched == ["r-cccccccccccccccc"]


def test_legacy_unowned_job_owned_on_file_backend_only(monkeypatch) -> None:
    monkeypatch.setenv("API_INSTANCE_ID", "cloud-run-rev-1")
    unowned = {"run_id": "r-dddddddddddddddd", "status": "queued"}

    monkeypatch.setattr("src.db.connection.is_postgres", lambda: False)
    assert api_jobs._is_owned(unowned) is True

    monkeypatch.setattr("src.db.connection.is_postgres", lambda: True)
    assert api_jobs._is_owned(unowned) is False
