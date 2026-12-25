"""AuthStore create_user/list_users + login 200 / wrong-password 401 / duplicate email tests."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def test_file_auth_store_create_login_duplicate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///storage/pipeline.db")
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("API_USERS_FILE", str(tmp_path / "users.json"))

    from src.api.app import create_app
    from src.api.config import get_settings
    from src.api.users import add_user

    get_settings.cache_clear()
    email = "filetest@example.com"
    pw = secrets.token_urlsafe(24)

    u = add_user(email, "File Tester", "analyst", pw)
    assert u["email"] == email
    assert u["role"] == "analyst"

    with pytest.raises(SystemExit, match="already exists"):
        add_user(email, "Dup Tester", "analyst", pw)

    app = create_app()
    with TestClient(app) as client:
        ok = client.post("/api/auth/login", json={"email": email, "password": pw})
        assert ok.status_code == 200, ok.text
        bad = client.post("/api/auth/login", json={"email": email, "password": pw + "-wrong"})
        assert bad.status_code == 401, bad.text
    get_settings.cache_clear()


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL", "").startswith("postgres"),
    reason="TEST_POSTGRES_URL not configured",
)
def test_pg_auth_store_create_login_duplicate(monkeypatch: pytest.MonkeyPatch) -> None:
    pg_url = os.environ["TEST_POSTGRES_URL"]
    monkeypatch.setenv("DATABASE_URL", pg_url)

    from src.api.app import create_app
    from src.api.users import add_user
    from src.db.connection import connect_postgres_with_retry

    email = f"pgtest-{secrets.token_hex(4)}@example.com"
    pw = secrets.token_urlsafe(24)
    try:
        u = add_user(email, "PG Tester", "analyst", pw)
        assert u["email"] == email
        assert u["role"] == "analyst"

        with pytest.raises(SystemExit, match="already exists"):
            add_user(email, "Dup Tester", "analyst", pw)

        app = create_app()
        with TestClient(app) as client:
            ok = client.post("/api/auth/login", json={"email": email, "password": pw})
            assert ok.status_code == 200, ok.text
            bad = client.post("/api/auth/login", json={"email": email, "password": pw + "-wrong"})
            assert bad.status_code == 401, bad.text
    finally:
        with connect_postgres_with_retry(pg_url) as con:
            con.execute("DELETE FROM sessions WHERE user_id = %s", (u["id"],))
            con.execute("DELETE FROM users WHERE email = %s", (email,))
            con.commit()
