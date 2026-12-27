"""Tests for Supervisor database traffic reduction (3d)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.api import jobs as api_jobs


def test_supervisor_tick_queries_non_terminal_once_when_idle(monkeypatch, tmp_path: Path) -> None:
    calls = {"list_jobs": 0, "list_non_terminal": 0}

    monkeypatch.setattr(api_jobs, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path, runs_dir=tmp_path / "runs", concurrency=1))
    monkeypatch.setattr(
        api_jobs,
        "list_jobs",
        lambda: calls.__setitem__("list_jobs", calls["list_jobs"] + 1) or [],
    )
    monkeypatch.setattr(
        api_jobs,
        "list_non_terminal_jobs",
        lambda owner=None: calls.__setitem__("list_non_terminal", calls["list_non_terminal"] + 1) or [],
    )

    sup = api_jobs.Supervisor()
    busy = sup.tick()

    assert busy is False
    assert calls["list_jobs"] == 0
    assert calls["list_non_terminal"] == 1


def test_supervisor_loop_sleeps_2s_when_idle_and_half_s_when_busy(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(api_jobs, "get_settings", lambda: SimpleNamespace(data_dir=tmp_path, runs_dir=tmp_path / "runs", concurrency=1))
    sup = api_jobs.Supervisor()
    waits: list[float] = []
    outcomes = iter([False, True])

    def fake_tick() -> bool:
        return next(outcomes)

    def fake_wait(timeout: float) -> bool:
        waits.append(timeout)
        if len(waits) >= 2:
            sup._stop.set()
        return True

    monkeypatch.setattr(sup, "tick", fake_tick)
    monkeypatch.setattr(sup._stop, "wait", fake_wait)
    sup._loop()

    assert waits == [2.0, 0.5]
