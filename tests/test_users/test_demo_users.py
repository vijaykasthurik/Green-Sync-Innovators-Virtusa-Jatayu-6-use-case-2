"""Tests for Milestone D1: five deterministic demo borrower accounts."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api import users_demo
from src.users.store import in_cohort, list_demo_users, seed_demo_users


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("API_DATA_DIR", str(tmp_path / "data"))
    from src.api.config import get_settings

    get_settings.cache_clear()
    users_demo.set_decision_fetcher(None)
    app = FastAPI()
    app.include_router(users_demo.router)
    yield TestClient(app)
    users_demo.set_decision_fetcher(None)
    get_settings.cache_clear()


def test_five_demo_users_seed_identically_twice(tmp_path):
    db = tmp_path / "demo_users.db"
    first = seed_demo_users(db)
    second = seed_demo_users(db)
    stored = list_demo_users(db)

    assert len(first) == 5
    assert first == second == stored
    assert [(u.user_id, u.name, u.customer_id, u.segment) for u in stored] == [
        ("user-1", "Asha Menon", "CUST-10001", "MSE"),
        ("user-2", "Rahul Iyer", "CUST-10002", "MSE"),
        ("user-3", "Fatima Sheikh", "CUST-10003", "MSE"),
        ("user-4", "Joseph Thomas", "CUST-10004", "MSE"),
        ("user-5", "Priya Nair", "CUST-10005", "MSE"),
    ]


# Explicit 25 assertions: 5 users x 5 stages
@pytest.mark.parametrize(
    ("stage", "user_id", "expected"),
    [
        # Stage 0: nobody
        (0, "user-1", False),
        (0, "user-2", False),
        (0, "user-3", False),
        (0, "user-4", False),
        (0, "user-5", False),
        # Stage 5: user-1
        (5, "user-1", True),
        (5, "user-2", False),
        (5, "user-3", False),
        (5, "user-4", False),
        (5, "user-5", False),
        # Stage 25: user-1, user-2
        (25, "user-1", True),
        (25, "user-2", True),
        (25, "user-3", False),
        (25, "user-4", False),
        (25, "user-5", False),
        # Stage 50: user-1, user-2, user-3
        (50, "user-1", True),
        (50, "user-2", True),
        (50, "user-3", True),
        (50, "user-4", False),
        (50, "user-5", False),
        # Stage 100: all five
        (100, "user-1", True),
        (100, "user-2", True),
        (100, "user-3", True),
        (100, "user-4", True),
        (100, "user-5", True),
    ],
)
def test_in_cohort_ladder_all_25_assertions(stage: int, user_id: str, expected: bool):
    assert in_cohort(user_id, stage) is expected


def test_list_users_endpoint_cohort_membership(client):
    r = client.get("/api/demo/users?stage=25")
    assert r.status_code == 200
    body = r.json()
    assert len(body) == 5
    by_id = {u["user_id"]: u for u in body}
    assert by_id["user-1"]["in_cohort"] is True
    assert by_id["user-2"]["in_cohort"] is True
    assert by_id["user-3"]["in_cohort"] is False
    assert by_id["user-4"]["in_cohort"] is False
    assert by_id["user-5"]["in_cohort"] is False
    assert by_id["user-1"]["current_stage"] == 25


def test_single_user_returns_null_and_reason_when_engine_unavailable(client):
    r = client.get("/api/demo/users/user-1?stage=5")
    assert r.status_code == 200
    body = r.json()
    assert body["user_id"] == "user-1"
    assert body["name"] == "Asha Menon"
    assert body["customer_id"] == "CUST-10001"
    assert body["segment"] == "MSE"
    assert body["in_cohort"] is True
    assert body["current_stage"] == 5
    assert body["decision"] is None
    assert body["source"] is None
    assert body["reason"] == "decision engine not available"


def test_single_user_returns_source_quote_when_decision_engine_present(client):
    def _fake_fetcher(user_id: str):
        assert user_id == "user-1"
        return {
            "decision": {
                "outcome": "collateral_free",
                "rule_id": "RULE-MSE-COLLATERAL-01",
                "rule_version": 8,
                "reason": "facility amount within updated limit",
            },
            "source": {
                "circular": "RBI/2026-27/12",
                "quote": "collateral free loans up to 25 lakh",
                "page": 3,
            },
        }

    users_demo.set_decision_fetcher(_fake_fetcher)
    r = client.get("/api/demo/users/user-1?stage=5")
    assert r.status_code == 200
    body = r.json()
    assert body["decision"]["outcome"] == "collateral_free"
    assert body["decision"]["rule_version"] == 8
    assert body["source"] == {
        "circular": "RBI/2026-27/12",
        "quote": "collateral free loans up to 25 lakh",
        "page": 3,
    }
    assert body["reason"] is None


def test_single_user_404_and_invalid_stage_422(client):
    assert client.get("/api/demo/users/user-999").status_code == 404
    assert client.get("/api/demo/users?stage=13").status_code == 422
    assert client.get("/api/demo/users/user-1?stage=13").status_code == 422


def test_fresh_app_startup_seeds_five_demo_users_idempotently(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setenv("API_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("API_RUN_SUPERVISOR", "false")
    from src.api.app import create_app
    from src.api.config import get_settings

    get_settings.cache_clear()
    try:
        app = create_app()
        with TestClient(app) as tc:
            db = tmp_path / "data" / "demo_users.db"
            assert db.is_file()
            # Calling seed_demo_users again keeps row count at exactly 5.
            seed_demo_users(db)
            conn = sqlite3.connect(str(db))
            try:
                count = conn.execute("SELECT COUNT(*) FROM demo_users").fetchone()[0]
            finally:
                conn.close()
            assert count == 5

            r = tc.get("/api/demo/users")
            assert r.status_code == 200
            assert len(r.json()) == 5
    finally:
        get_settings.cache_clear()
