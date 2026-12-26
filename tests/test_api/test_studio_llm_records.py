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


def test_studio_calls_masks_raw_fallback_reason_and_zero_leaks(monkeypatch) -> None:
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
                    "slot": "a2",
                    "key_alias": "bedrock-key-1",
                    "attempt_number": 2,
                    "http_status": 429,
                    "latency_ms": 900.0,
                    "tokens": 500,
                    "cached": False,
                    "http_429_retries": 1,
                    "used_fallback": True,
                    "fallback_reason": "AWS Bedrock Amazon Nova throttled 429 on https://bedrock-runtime.ap-south-1.amazonaws.com",
                }
            ]
        },
    )
    monkeypatch.setattr(studio, "_store", lambda rid: None)

    monkeypatch.setattr(studio.readmodels, "load_audit", lambda rid: [])
    monkeypatch.setattr(studio.jobs, "read_events", lambda rid: [])

    app = create_app()
    admin = User(id="u-test", email="t@test.local", name="T", role="admin")
    app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="csrf")
    with TestClient(app) as client:
        r_calls = client.get("/api/studio/runs/r-0123456789abcdef/calls")
        r_metrics = client.get("/api/studio/runs/r-0123456789abcdef/metrics")
    assert r_calls.status_code == 200
    assert r_calls.json()[0]["fallback_reason"] == "rate_limited"
    blob = (r_calls.text + "\n" + r_metrics.text).lower()
    for term in (
        "bedrock", "typhoon", "nvidia", "ollama", "11434",
        "anthropic", "claude", "amazon", "aws", "nova", "titan",
        "cohere", "mistral", "llama", "deepseek", "qwen", "gemma",
        "openai", "ocria", "liteparse", "rapidocr", "doctr", "bge-m3", "scb10x", "absk",
    ):
        assert term not in blob, f"Leaked term {term!r} in studio response"


def test_studio_costs_uses_config_pricing_and_no_leaks(monkeypatch) -> None:
    from src.agents.client import estimate_call_cost_usd, load_slot_pricing

    pricing = load_slot_pricing()
    assert set(("a1", "a2", "a3", "a4", "a5", "mid")).issubset(pricing.keys())
    assert estimate_call_cost_usd("a1", 2000, cached=False, pricing=pricing) == round(
        (2000 / 1_000_000.0) * pricing["a1"], 8
    )
    assert estimate_call_cost_usd("a1", 2000, cached=True, pricing=pricing) == 0.0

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
                {"slot": "a1", "tokens": 2000, "cached": False},
                {"slot": "a2", "tokens": 1000, "cached": True},
            ]
        },
    )
    app = create_app()
    admin = User(id="u-test", email="t@test.local", name="T", role="admin")
    app.dependency_overrides[current_session] = lambda: SessionCtx(user=admin, csrf="csrf")
    with TestClient(app) as client:
        resp = client.get("/api/studio/runs/r-0123456789abcdef/costs")
    assert resp.status_code == 200
    body = resp.json()
    assert body["calls_total"] == 2
    assert body["calls_with_cost"] == 2
    assert body["total_cost_usd"] > 0
    assert body["is_estimate"] is True
    assert body["label"] == "estimate"
    assert body["by_slot"]["a2"]["estimated_cost_usd"] == 0.0
    blob = resp.text.lower()
    for term in ("bedrock", "typhoon", "nvidia", "ollama", "openai", "qwen", "mistral", "minimax", "moonshot"):
        assert term not in blob, f"Leaked term {term!r} in costs response"


def test_llm_client_call_entry_records_est_cost_using_self_slot(monkeypatch) -> None:
    from types import SimpleNamespace

    from src.agents import client as cmod
    from src.agents.base import ChainEntry, ModelConfig

    cmod.reset_run_controls()
    cfg = ModelConfig(provider="bedrock", model="stub-model", fallback=None)
    lc = cmod.LLMClient(slot="a1", config=cfg, use_cache=False)

    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))],
        usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=500, total_tokens=1500),
    )
    fake_sdk = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: fake_resp))
    )
    monkeypatch.setattr(lc, "_transport_for", lambda entry: fake_sdk)
    entry = ChainEntry(provider="bedrock", key=1, model="stub-model")
    content, usage = lc._call_entry(entry, 1, "sys", "user")
    assert content == '{"ok": true}'
    assert usage.total_tokens == 1500
    assert cmod._RUN_EST_COST_USD > 0.0
