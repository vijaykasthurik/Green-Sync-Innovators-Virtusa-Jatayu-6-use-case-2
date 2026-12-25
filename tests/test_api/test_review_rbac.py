"""Regression test: viewer (and other non-analyst roles) cannot mark pages reviewed."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api import config
from src.api.app import create_app
from src.api.users import add_user
from tests.test_api.conftest import _seed_run


def test_viewer_cannot_post_page_review(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "api"
    data_dir.mkdir()
    monkeypatch.setenv("API_DATA_DIR", str(data_dir))
    monkeypatch.setenv("API_RUN_SUPERVISOR", "false")
    monkeypatch.setenv("API_SECURE_COOKIES", "false")
    config.get_settings.cache_clear()
    try:
        viewer = add_user("viewer@test.local", "Viewer", "viewer", "pw-12345678")
        analyst = add_user("analyst@test.local", "Analyst", "analyst", "pw-12345678")
        _seed_run(data_dir / "runs", "digital", "r-00000000000000d1", analyst["id"])

        with TestClient(create_app()) as tc:
            r_v = tc.post(
                "/api/auth/login", json={"email": "viewer@test.local", "password": "pw-12345678"}
            )
            assert r_v.status_code == 200
            csrf_v = r_v.json()["csrf"]
            resp_v = tc.post(
                "/api/studio/runs/r-00000000000000d1/reviews",
                headers={"X-CSRF-Token": csrf_v},
                json={"page": 1, "reviewed": True},
            )
            assert resp_v.status_code == 403, (
                f"Expected 403 for viewer {viewer['id']}, got {resp_v.status_code}: {resp_v.text}"
            )

            # Analyst can still mark a page reviewed
            r_a = tc.post(
                "/api/auth/login", json={"email": "analyst@test.local", "password": "pw-12345678"}
            )
            assert r_a.status_code == 200
            csrf_a = r_a.json()["csrf"]
            resp_a = tc.post(
                "/api/studio/runs/r-00000000000000d1/reviews",
                headers={"X-CSRF-Token": csrf_a},
                json={"page": 1, "reviewed": True},
            )
            assert resp_a.status_code == 200
            assert resp_a.json()["pages"]["1"] is True
    finally:
        config.get_settings.cache_clear()
