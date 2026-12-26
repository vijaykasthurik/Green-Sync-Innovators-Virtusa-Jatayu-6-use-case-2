"""The seven demonstration accounts: one per role, hashed, and safe to seed twice."""

from __future__ import annotations

import json

import pytest

from scripts.seed_demo_accounts import DEMO_ACCOUNTS, seed
from src.api.auth import ROLE_RANK, PasswordFileProvider
from src.api.config import get_settings


@pytest.fixture
def users_file(tmp_path, monkeypatch):
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("API_USERS_FILE", raising=False)
    for role in DEMO_ACCOUNTS:
        monkeypatch.delenv(f"VINCARA_PW_{role.upper()}", raising=False)
    get_settings.cache_clear()
    yield tmp_path / "users.json"
    get_settings.cache_clear()


def test_every_role_has_one_account_that_signs_in(users_file, capsys):
    seed()
    said = capsys.readouterr().out
    assert set(DEMO_ACCOUNTS) == set(ROLE_RANK)
    assert len({name for name, _ in DEMO_ACCOUNTS.values()}) == 7
    assert len({pw for _, pw in DEMO_ACCOUNTS.values()}) == 7
    stored = users_file.read_text("utf-8")
    assert len(json.loads(stored)["users"]) == 7
    for role, (name, pw) in DEMO_ACCOUNTS.items():
        user = PasswordFileProvider().authenticate(f"{role}@vincara.os", pw)
        assert user is not None and (user.role, user.name) == (role, name)
        assert pw not in stored
        assert pw not in said


def test_seeding_twice_changes_nothing(users_file, monkeypatch):
    seed()
    before = users_file.read_bytes()
    monkeypatch.setenv("VINCARA_PW_ADMIN", "a different password")
    seed()
    assert users_file.read_bytes() == before


def test_the_environment_sets_the_password(users_file, monkeypatch):
    monkeypatch.setenv("VINCARA_PW_RISK", "chosen by the team")
    monkeypatch.setenv("VINCARA_PW_IT", "")  # as copied from .env.example
    seed()
    sign_in = PasswordFileProvider().authenticate
    assert sign_in("risk@vincara.os", "chosen by the team")
    assert not sign_in("risk@vincara.os", DEMO_ACCOUNTS["risk"][1])
    assert sign_in("it@vincara.os", DEMO_ACCOUNTS["it"][1])


def test_a_short_password_is_refused_by_the_variable_name(users_file, monkeypatch):
    monkeypatch.setenv("VINCARA_PW_ANALYST", "short")
    with pytest.raises(SystemExit) as e:
        seed()
    assert "VINCARA_PW_ANALYST" in str(e.value)
    assert "short" not in str(e.value)
