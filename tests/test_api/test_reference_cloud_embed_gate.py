"""Tests for src/api/reference.py cloud embed chain health gate (no Ollama)."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from src.api import reference
from src.knowledge.embed import EmbeddingUnavailableError, EmbedEntry


def _fake_settings(policy_pdf: Path) -> SimpleNamespace:
    return SimpleNamespace(
        policy_mode="auto",
        reference_policy_pdf=policy_pdf,
        reference_profile=policy_pdf,
        reference_rules=None,
        reference_active_obligations=None,
    )


@pytest.fixture(autouse=True)
def _reset_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    reference._embed_cache = None
    monkeypatch.setattr(reference, "_chosen_policy", lambda choice: (None, Path(__file__), None))


def test_cloud_chain_up_includes_policy_and_never_hits_localhost(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy = tmp_path / "policy.pdf"
    policy.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(reference, "get_settings", lambda: _fake_settings(policy))
    monkeypatch.setattr(reference, "_chosen_policy", lambda choice: (None, policy, None))
    monkeypatch.setenv("BEDROCK_API_KEY_2", "dummy-key")

    entry = EmbedEntry(
        alias="embed_primary",
        provider="bedrock",
        model="fake-model",
        kind="titan_invoke",
        dim=1024,
        keys=(2,),
        timeout_s=2.0,
    )
    seen_urls: list[str] = []

    def fake_get(url: str, *args, **kwargs):
        seen_urls.append(str(url))
        raise AssertionError(f"Unexpected httpx.get to {url}")

    def fake_post(url: str, *args, **kwargs):
        seen_urls.append(str(url))
        assert "localhost" not in str(url) and "11434" not in str(url)
        req = httpx.Request("POST", str(url))
        return httpx.Response(200, json={"embedding": [0.1] * 1024}, request=req)

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr("src.knowledge.embed.load_embed_chain", lambda: [entry])

    assert reference.policy_decision() == (True, None)
    assert len(seen_urls) == 1
    assert "localhost" not in seen_urls[0] and "11434" not in seen_urls[0]
    # Second call within 5 min hits the cache (no second HTTP call).
    assert reference.policy_decision() == (True, None)
    assert len(seen_urls) == 1


def test_all_providers_down_excludes_policy_with_same_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy = tmp_path / "policy.pdf"
    policy.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(reference, "get_settings", lambda: _fake_settings(policy))
    monkeypatch.setattr(reference, "_chosen_policy", lambda choice: (None, policy, None))
    monkeypatch.setenv("BEDROCK_API_KEY_2", "dummy-key")

    entry = EmbedEntry(
        alias="embed_primary",
        provider="bedrock",
        model="fake-model",
        kind="titan_invoke",
        dim=1024,
        keys=(2,),
        timeout_s=2.0,
    )

    def fail_encode(self, texts):
        raise EmbeddingUnavailableError("all failed")

    monkeypatch.setattr("src.knowledge.embed.load_embed_chain", lambda: [entry])
    monkeypatch.setattr("src.knowledge.embed.CloudEmbedderChain.encode", fail_encode)
    monkeypatch.setattr(
        httpx, "get", lambda url, *a, **k: (_ for _ in ()).throw(AssertionError(url))
    )

    assert reference.policy_decision() == (False, "the policy comparison service was not running")


def test_probe_timeout_treated_as_unknown_and_allows_policy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    policy = tmp_path / "policy.pdf"
    policy.write_bytes(b"%PDF-1.4 test")
    monkeypatch.setattr(reference, "get_settings", lambda: _fake_settings(policy))
    monkeypatch.setattr(reference, "_chosen_policy", lambda choice: (None, policy, None))
    monkeypatch.setattr(reference, "_EMBED_PROBE_TIMEOUT_S", 0.05)

    def slow_probe() -> bool:
        time.sleep(0.3)
        return False

    monkeypatch.setattr(reference, "_probe_cloud_embed_chain", slow_probe)

    assert reference.policy_decision() == (True, None)
    # Timeout result must not poison the cache.
    assert reference._embed_cache is None
