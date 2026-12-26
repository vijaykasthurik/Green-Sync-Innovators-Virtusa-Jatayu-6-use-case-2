"""Tests ensuring multi-worker startup requires API_SESSION_SECRET."""

from __future__ import annotations

import pytest

from src.api.app import create_app
from src.api.config import get_settings


def test_refuses_multi_worker_without_session_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.delenv("API_SESSION_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="API_SESSION_SECRET must be set"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_allows_multi_worker_with_session_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    monkeypatch.setenv("API_SESSION_SECRET", "shared-secret-for-test")
    get_settings.cache_clear()
    try:
        app = create_app()
        assert app is not None
    finally:
        get_settings.cache_clear()


def test_allows_single_worker_without_session_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    monkeypatch.delenv("API_SESSION_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        app = create_app()
        assert app is not None
    finally:
        get_settings.cache_clear()
