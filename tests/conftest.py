"""Global test isolation guard: NEVER allow the test suite to touch DATABASE_URL (Neon main).

- Captures the host of DATABASE_URL (if present) solely to detect accidental aliasing.
- Removes DATABASE_URL from os.environ for the entire pytest session.
- Wraps dotenv.load_dotenv so test modules calling load_dotenv('.env') cannot re-add DATABASE_URL.
- Postgres tests must opt into TEST_POSTGRES_URL explicitly.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import dotenv
import pytest

_ORIG_LOAD_DOTENV = dotenv.load_dotenv
_MAIN_DB_HOST = ""


def _read_main_db_host() -> str:
    raw = os.environ.get("DATABASE_URL", "")
    if not raw:
        env_file = Path(__file__).resolve().parents[1] / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s.startswith("DATABASE_URL="):
                    raw = s.split("=", 1)[1].strip().strip('"').strip("'")
                    break
    if not raw:
        return ""
    return (urlparse(raw).hostname or "").lower()


def _safe_load_dotenv(*args: Any, **kwargs: Any) -> bool:
    """Call load_dotenv normally, then strip DATABASE_URL so tests stay on file/SQLite."""
    ok = _ORIG_LOAD_DOTENV(*args, **kwargs)
    os.environ.pop("DATABASE_URL", None)
    return ok


def get_test_postgres_url() -> str | None:
    """Return TEST_POSTGRES_URL only if it is configured and distinct from main DATABASE_URL."""
    url = os.environ.get("TEST_POSTGRES_URL", "").strip()
    if not url.startswith("postgres"):
        return None
    test_host = (urlparse(url).hostname or "").lower()
    if _MAIN_DB_HOST and test_host == _MAIN_DB_HOST:
        pytest.skip(
            "REFUSING TO RUN: TEST_POSTGRES_URL points to the same host as DATABASE_URL (main)!"
        )
    return url


def pytest_configure(config: pytest.Config) -> None:
    del config
    global _MAIN_DB_HOST
    _MAIN_DB_HOST = _read_main_db_host()
    os.environ.pop("DATABASE_URL", None)
    dotenv.load_dotenv = _safe_load_dotenv


@pytest.fixture(autouse=True)
def _isolate_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
