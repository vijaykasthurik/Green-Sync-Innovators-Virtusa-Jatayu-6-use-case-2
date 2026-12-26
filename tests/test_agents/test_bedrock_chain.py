"""Unit tests for Phase 1 Bedrock provider chain — conditions (a) through (f)."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from openai import (
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    RateLimitError,
)

from src.agents.base import ChainEntry, ModelConfig, load_model_configs, model_family
from src.agents.client import (
    CapReachedError,
    LLMClient,
    build_independence_note,
    get_disabled_key_aliases,
    get_key_limiter,
    reset_run_controls,
)
from src.audit.alias import alias_names
from src.report.store import resolve_execution_mode


def _req() -> httpx.Request:
    return httpx.Request("POST", "https://example.invalid/v1/chat/completions")


def _resp(status: int) -> httpx.Response:
    return httpx.Response(status, request=_req())


def test_a_all_slots_eight_entries_and_cross_family() -> None:
    cfgs = load_model_configs()
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        assert len(cfgs[slot].chain) == 8, f"{slot} expected 8 chain entries"
        assert [e.provider for e in cfgs[slot].chain] == [
            "bedrock",
            "bedrock",
            "bedrock",
            "bedrock",
            "bedrock",
            "typhoon",
            "typhoon",
            "nim",
        ]
    assert model_family(cfgs["a1"].model) != model_family(cfgs["a2"].model)
    assert model_family(cfgs["a3"].model) != model_family(cfgs["a4"].model)
    assert model_family(cfgs["a5"].model) not in {
        model_family(cfgs["a3"].model),
        model_family(cfgs["a4"].model),
    }


def test_b_alias_masks_bedrock_ids_hosts_and_key_names() -> None:
    sample = {
        "model": "openai.gpt-oss-120b",
        "verifier": "qwen.qwen3-next-80b-a3b-instruct",
        "judge": "moonshotai.kimi-k2.5",
        "host_a": "bedrock-mantle.ap-south-1.api.aws",
        "host_b": "bedrock-runtime.ap-south-1.amazonaws.com",
        "env": "BEDROCK_API_KEY_1",
        "key_alias": "bedrock-3",
        "error": "Amazon Bedrock key failed on kimi in ap-south-1",
    }
    out = json.dumps(alias_names(sample)).lower()
    for forbidden in (
        "openai.gpt-oss",
        "qwen.qwen3",
        "moonshotai",
        "bedrock-mantle",
        "bedrock-runtime",
        "amazonaws.com",
        "bedrock_api_key",
        "bedrock-3",
        "amazon",
        "bedrock",
        "kimi",
    ):
        assert forbidden not in out, f"leaked {forbidden!r} in {out}"


def test_c_independence_note_and_execution_mode() -> None:
    note_distinct = build_independence_note(a1_a2_same_family=False, a3_a4_same_family=False)
    assert "distinct families" in note_distinct.lower()
    note_same = build_independence_note(a1_a2_same_family=True, a3_a4_same_family=True)
    assert "same" in note_same.lower()
    assert resolve_execution_mode([{"provider": "bedrock"}]) == "live_service_c"
    assert resolve_execution_mode([{"provider": "typhoon"}]) == "live_service_a"
    assert (
        resolve_execution_mode([{"provider": "bedrock"}, {"provider": "typhoon"}])
        == "live_hybrid"
    )


def test_d_call_cap_stops_cleanly(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    reset_run_controls()
    monkeypatch.setenv("MAX_CALLS_PER_RUN", "1")
    monkeypatch.setenv("MAX_COST_PER_RUN_USD", "0")
    calls = {"n": 0}

    def fake_create(**_kw: Any) -> Any:
        calls["n"] += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    cfg = ModelConfig(
        provider="bedrock",
        model="openai.gpt-oss-120b",
        chain=[
            ChainEntry(
                provider="bedrock", key=1, model="openai.gpt-oss-120b", key_env="BEDROCK_API_KEY_1"
            )
        ],
    )
    llm = LLMClient(slot="a1", config=cfg, client=fake_client, cache_dir=tmp_path, use_cache=False)
    llm.complete("sys", "u1")
    with pytest.raises(CapReachedError, match="stopped_cap_reached"):
        llm.complete("sys", "u2")
    assert calls["n"] == 1
    reset_run_controls()


def test_e_cache_key_unchanged_and_separate_rate_limiters() -> None:
    cfg = load_model_configs()["a1"]
    c1 = LLMClient(slot="a1", config=cfg, use_cache=False)
    k1 = c1._cache_key("openai.gpt-oss-120b", "sys", "user", None, provider="bedrock")
    k2 = c1._cache_key("openai.gpt-oss-120b", "sys", "user", None, provider="bedrock")
    assert k1 == k2
    assert get_key_limiter("bedrock-1") is not get_key_limiter("bedrock-2")


def test_f_failover_429_auth_disable_timeout_then_key4(
    monkeypatch: pytest.MonkeyPatch, tmp_path, caplog: pytest.LogCaptureFixture
) -> None:
    reset_run_controls()
    monkeypatch.delenv("BEDROCK_KEYS_ENABLED", raising=False)
    monkeypatch.delenv("MAX_CALLS_PER_RUN", raising=False)
    monkeypatch.delenv("MAX_COST_PER_RUN_USD", raising=False)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    attempts: list[str] = []

    def _make_fake(alias: str) -> Any:
        def _create(**_kw: Any) -> Any:
            attempts.append(alias)
            if alias == "bedrock-1":
                raise RateLimitError("rate limited", response=_resp(429), body=None)
            if alias == "bedrock-2":
                raise AuthenticationError("bad key", response=_resp(401), body=None)
            if alias == "bedrock-3":
                raise APITimeoutError(request=_req())
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="success-from-4"))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )

        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))

    cfg = ModelConfig(
        provider="bedrock",
        model="openai.gpt-oss-120b",
        chain=[
            ChainEntry(
                provider="bedrock",
                key=i,
                model="openai.gpt-oss-120b",
                key_env=f"BEDROCK_API_KEY_{i}",
            )
            for i in range(1, 5)
        ],
    )
    llm = LLMClient(slot="a1", config=cfg, cache_dir=tmp_path, use_cache=False)
    monkeypatch.setattr(llm, "_transport_for", lambda entry: _make_fake(entry.key_alias))

    with caplog.at_level(logging.WARNING):
        text, usage = llm.complete("sys", "user")

    assert text == "success-from-4"
    assert usage.key_alias == "bedrock-4"
    # key#1 retried once on 429; key#2 disabled on auth; key#3 retried once on timeout; key#4 succeeded  # noqa: E501
    assert attempts.count("bedrock-1") == 2
    assert attempts.count("bedrock-2") == 1
    assert attempts.count("bedrock-3") == 2
    assert attempts.count("bedrock-4") == 1
    assert "bedrock-2" in get_disabled_key_aliases()
    assert "key#2 disabled: AuthenticationError" in caplog.text
    reset_run_controls()


def test_f_400_does_not_advance(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    reset_run_controls()
    attempts: list[str] = []

    def _make_fake(alias: str) -> Any:
        def _create(**_kw: Any) -> Any:
            attempts.append(alias)
            raise BadRequestError("bad kwargs", response=_resp(400), body=None)

        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=_create)))

    cfg = ModelConfig(
        provider="bedrock",
        model="openai.gpt-oss-120b",
        chain=[
            ChainEntry(
                provider="bedrock", key=1, model="openai.gpt-oss-120b", key_env="BEDROCK_API_KEY_1"
            ),
            ChainEntry(
                provider="bedrock", key=2, model="openai.gpt-oss-120b", key_env="BEDROCK_API_KEY_2"
            ),
        ],
    )
    llm = LLMClient(slot="a1", config=cfg, cache_dir=tmp_path, use_cache=False)
    monkeypatch.setattr(llm, "_transport_for", lambda entry: _make_fake(entry.key_alias))

    with pytest.raises(Exception):  # noqa: B017
        llm.complete("sys", "user")
    assert attempts == ["bedrock-1"]
    reset_run_controls()


def test_b_output_boundary_masks_ocr_engine_while_internal_preserves_it() -> None:
    from src.api.sanitize import clean_obj

    raw = {
        "ocr_backend": "ocria-nano",
        "models": {"a1": {"all_families": ["openai"]}, "a2": {"all_families": ["qwen"]}},
        "primary_family": "moonshot",
    }
    internal = alias_names(raw)
    assert internal["ocr_backend"] == "ocria-nano"
    assert internal["models"]["a1"]["all_families"] == ["openai"]
    assert internal["models"]["a2"]["all_families"] == ["qwen"]
    assert internal["primary_family"] == "moonshot"
    external = json.dumps(clean_obj(internal)).lower()
    for term in ("ocria", "openai", "qwen", "moonshot"):
        assert term not in external, f"leaked {term!r} at output boundary: {external}"
