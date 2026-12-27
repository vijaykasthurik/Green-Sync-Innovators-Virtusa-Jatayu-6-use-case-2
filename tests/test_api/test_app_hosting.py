"""Tests for hosting-related src.api.app.main() configuration."""

from __future__ import annotations

import uvicorn

from src.api import app as api_app


def test_main_prefers_port_env_over_api_port(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: captured.update({"args": a, "kw": kw}))
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.setenv("API_PORT", "8123")

    api_app.main()

    assert captured["kw"]["port"] == 9090


def test_main_falls_back_to_api_port_then_8000(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: captured.update({"args": a, "kw": kw}))
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setenv("API_PORT", "8123")

    api_app.main()
    assert captured["kw"]["port"] == 8123

    monkeypatch.delenv("API_PORT", raising=False)
    api_app.main()
    assert captured["kw"]["port"] == 8000


def test_main_sets_graceful_shutdown_timeout(monkeypatch) -> None:
    captured: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: captured.update({"args": a, "kw": kw}))

    api_app.main()

    assert captured["kw"]["timeout_graceful_shutdown"] == 3
