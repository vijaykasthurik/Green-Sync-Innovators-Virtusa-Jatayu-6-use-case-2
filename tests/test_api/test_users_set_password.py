"""Tests for src.api.users.set_password on FileAuthStore."""

from __future__ import annotations

import time
from pathlib import Path

from src.api import auth, config, users
from src.db.stores.file_backend import FileAuthStore


def test_set_password_updates_hash_and_revokes_sessions(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    config.get_settings.cache_clear()
    try:
        store = FileAuthStore()
        monkeypatch.setattr(users, "get_stores", lambda: type("S", (), {"auth": store})())

        u = users.add_user("ops@example.com", "Ops User", "analyst", "initial-pass-123")
        store.create_session("sid-1", u["id"], "csrf-1", time.time(), time.time() + 3600)
        store.create_session("sid-2", "other-user", "csrf-2", time.time(), time.time() + 3600)

        updated, revoked = users.set_password("OPS@example.com", "new-secret-pass-456")

        assert updated["id"] == u["id"]
        assert revoked == 1
        assert store.get_session("sid-1") is None
        assert store.get_session("sid-2") is not None
        assert auth._hasher.verify(updated["password_hash"], "new-secret-pass-456")
        try:
            auth._hasher.verify(updated["password_hash"], "initial-pass-123")
            raise AssertionError("old password should no longer verify")
        except Exception:
            pass
    finally:
        config.get_settings.cache_clear()
