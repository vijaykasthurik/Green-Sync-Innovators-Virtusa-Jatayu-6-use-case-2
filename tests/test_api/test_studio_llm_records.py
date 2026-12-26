"""Tests verifying Studio /calls and /metrics read sanitized alias-only llm_records from artifact."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.api import studio
from src.api.app import create_app
from src.api.auth import SessionCtx, User, current_session


def test_studio_calls_reads_sanitized_llm_records_from_artifact(monkeypatch) -> None:
    monkeypatch.setattr(
        studio,
        "_job",
        lambda rid: {"run_id": rid, "status": "succeeded", "display_name": "test.pdf", "created_at": "2026-12-26T00:00:00+00:00"},
    )
    monkeypatch.setattr(
        studio.readmodels,
        "load_artifact",
        lambda rid: {
            "llm_records": [
                {
                    "slot": "a1",
                    "key_alias": "slot_a1",
                    "attempt_number": 1,
                    "http_status": 200,
                    "latency_ms": 412.5,
                    "tokens": 1200,
                    "cached": False,
                    "http_429_retries": 0,
                    "used_fallback": False,
                    "fallback_reason": None,
                }
            ]
        },
    )
    # Simulate Postgres where local backend/runs/*.json does not exist
    monkeypatch.setattr(studio, "_store", lambda rid: None)

    app = create_app()
    admin = User(id="u-test", email="t@test.local", name="T", role="admin")
    app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="csrf")
    with TestClient(app) as client:
        resp = client.get("/api/studio/runs/r-fake/calls")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["slot"] == "a1"
    assert body[0]["latency_ms"] == 412.5
    assert body[0]["tokens"] == 1200
    assert body[0]["model_id"] is None
