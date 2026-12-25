"""Tests for GET /api/gate2/waiting (read-only list of open Gate 2 versions)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api import config
from src.api.app import create_app
from src.api.users import add_user
from src.mockbank import seed as mockbank_seed
from src.store.rules import RuleStore


def test_gate2_waiting_lists_unsigned_drafts(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "api"
    data_dir.mkdir()
    monkeypatch.setenv("API_DATA_DIR", str(data_dir))
    monkeypatch.setenv("API_RUN_SUPERVISOR", "false")
    monkeypatch.setenv("API_SECURE_COOKIES", "false")
    config.get_settings.cache_clear()
    try:
        add_user("analyst@test.local", "Analyst", "analyst", "pw-12345678")
        add_user("compliance@test.local", "Compliance", "compliance", "pw-12345678")
        mockbank_seed.import_baseline(RuleStore(data_dir / "rules.sqlite3"), actor="seed")

        with TestClient(create_app()) as tc:
            r_a = tc.post(
                "/api/auth/login", json={"email": "analyst@test.local", "password": "pw-12345678"}
            )
            assert r_a.status_code == 200
            csrf = r_a.json()["csrf"]
            rd = tc.post(
                "/api/rules/RULE-MSE-COLLATERAL-01/versions",
                headers={"X-CSRF-Token": csrf},
                json={
                    "version": 8,
                    "dsl": (
                        "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
                        "THEN require_collateral = TRUE"
                    ),
                    "parent_version": 7,
                    "source_circular": "CIR-1",
                    "source_quote": "Loans up to 20 lakh collateral-free.",
                    "change_intent": "CI-001",
                },
            )
            assert rd.status_code == 201

            r_c = tc.post(
                "/api/auth/login",
                json={"email": "compliance@test.local", "password": "pw-12345678"},
            )
            assert r_c.status_code == 200
            w = tc.get("/api/gate2/waiting")
            assert w.status_code == 200
            items = w.json()["items"]
            assert len(items) == 1
            assert items[0]["rule_id"] == "RULE-MSE-COLLATERAL-01"
            assert items[0]["version"] == 8
            assert items[0]["change_intent"] == "CI-001"
            assert items[0]["has_backtest"] is False
    finally:
        config.get_settings.cache_clear()
