"""`users add` must never sit waiting for a prompt nobody can answer."""

from __future__ import annotations

import io
import sys

import pytest

from src.api import config, users
from tests.test_api.conftest import PASSWORD

ADD = ["users", "add", "cli@bank.test", "--name", "Cli User", "--role", "analyst"]


@pytest.fixture(autouse=True)
def users_file(tmp_path, monkeypatch):
    monkeypatch.setenv("API_USERS_FILE", str(tmp_path / "users.json"))
    monkeypatch.delenv("API_NEW_PASSWORD", raising=False)
    config.get_settings.cache_clear()
    yield tmp_path / "users.json"
    config.get_settings.cache_clear()


def test_password_from_standard_input(users_file, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", [*ADD, "--password-stdin"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORD + "\r\n"))
    users.main()
    assert "added cli@bank.test" in capsys.readouterr().out
    saved = users_file.read_text(encoding="utf-8")
    assert "cli@bank.test" in saved and PASSWORD not in saved


def test_no_terminal_stops_with_a_message(users_file, monkeypatch):
    monkeypatch.setattr(sys, "argv", ADD)
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    with pytest.raises(SystemExit, match="--password-stdin"):
        users.main()
    assert not users_file.exists()
