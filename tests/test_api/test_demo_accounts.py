"""Seven real accounts: one per role, 20+ char passwords, argon2-hashed via add_user."""

from __future__ import annotations

import json
import secrets

import pytest

from src.api.auth import ROLE_RANK, PasswordFileProvider
from src.api.config import get_settings
from src.api.users import add_user


@pytest.fixture
def users_file(tmp_path, monkeypatch):
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("API_USERS_FILE", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    yield tmp_path / "users.json"
    get_settings.cache_clear()


def test_every_role_has_one_account_that_signs_in(users_file, capsys):
    roles = sorted(ROLE_RANK)
    created: dict[str, tuple[str, str, str]] = {}
    for role in roles:
        email = f"{role}@bank-ops.example"
        name = f"User {role.title()}"
        pw = secrets.token_urlsafe(18)  # >= 24 chars
        assert len(pw) >= 20
        add_user(email, name, role, pw)
        created[role] = (email, name, pw)

    said = capsys.readouterr().out
    stored = users_file.read_text("utf-8")
    assert len(json.loads(stored)["users"]) == 7
    for role, (email, name, pw) in created.items():
        user = PasswordFileProvider().authenticate(email, pw)
        assert user is not None and (user.role, user.name) == (role, name)
        assert pw not in stored
        assert pw not in said


def test_duplicate_email_is_rejected(users_file):
    pw = secrets.token_urlsafe(18)
    add_user("ops@bank-ops.example", "Ops User", "analyst", pw)
    with pytest.raises(SystemExit):
        add_user("ops@bank-ops.example", "Ops User", "analyst", pw)


def test_short_password_is_refused(users_file):
    with pytest.raises(SystemExit) as e:
        add_user("ops@bank-ops.example", "Ops User", "analyst", "short")
    assert "at least 10 characters" in str(e.value)
    assert "short" not in str(e.value)
