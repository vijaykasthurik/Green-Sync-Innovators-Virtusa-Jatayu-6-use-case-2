"""Unit tests for CloudEmbedderChain (zero network, no Ollama required)."""

from __future__ import annotations

import logging

import httpx
import pytest

from src.api.sanitize import clean_obj
from src.knowledge.embed import (
    CloudEmbedderChain,
    EmbeddingUnavailableError,
    EmbedEntry,
    load_embed_chain,
)


def _http_err(status: int) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://example.invalid/invoke")
    resp = httpx.Response(status, request=req)
    return httpx.HTTPStatusError(f"HTTP {status}", request=req, response=resp)


def _entries() -> list[EmbedEntry]:
    return [
        EmbedEntry(
            alias="embed_primary",
            provider="bedrock",
            model="m-primary",
            kind="cohere_invoke",
            dim=4,
            keys=(2, 3),
        ),
        EmbedEntry(
            alias="embed_secondary",
            provider="bedrock",
            model="m-secondary",
            kind="titan_invoke",
            dim=4,
            keys=(2, 3),
        ),
    ]


def test_models_toml_embed_chain_order_and_dim() -> None:
    chain = load_embed_chain()
    assert [e.alias for e in chain] == ["embed_primary", "embed_secondary"]
    assert all(e.dim == 1024 for e in chain)


def test_one_model_per_run_reencodes_all_texts_on_mid_batch_switch() -> None:
    calls: list[tuple[str, str]] = []

    def fake_call(entry: EmbedEntry, _key: str, text: str) -> list[float]:
        calls.append((entry.alias, text))
        if entry.alias == "embed_primary" and text == "t2":
            raise RuntimeError("mid-batch failure")
        return [1.0, 0.0, 0.0, 0.0] if entry.alias == "embed_primary" else [0.0, 1.0, 0.0, 0.0]

    emb = CloudEmbedderChain(_entries(), call_fn=fake_call)
    vecs = emb.encode(["t1", "t2"])
    assert emb.active_alias == "embed_secondary"
    assert emb.used_fallback is True
    # Both texts must come from embed_secondary (never mixed vectors)
    assert vecs == [[0.0, 1.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]
    assert ("embed_secondary", "t1") in calls
    assert ("embed_secondary", "t2") in calls


def test_cache_keyed_by_model_alias_and_text_hash() -> None:
    live = {"n": 0}

    def fake_call(entry: EmbedEntry, _key: str, _text: str) -> list[float]:
        live["n"] += 1
        return [0.25, 0.25, 0.25, 0.25]

    emb = CloudEmbedderChain(_entries(), call_fn=fake_call)
    v1 = emb.encode(["same policy clause"])
    v2 = emb.encode(["same policy clause"])
    assert v1 == v2
    assert live["n"] == 1
    assert emb.cache_hits == 1


def test_dimension_mismatch_fails_never_pads() -> None:
    def bad_dim(_entry: EmbedEntry, _key: str, _text: str) -> list[float]:
        return [1.0, 0.0]  # wrong dim (2 != 4)

    emb = CloudEmbedderChain(_entries()[:1], call_fn=bad_dim)
    with pytest.raises(EmbeddingUnavailableError, match="not_compared_embedding_unavailable"):
        emb.encode(["hello"])


def test_auth_403_disables_key_masked(caplog: pytest.LogCaptureFixture) -> None:
    def fake_call(_entry: EmbedEntry, _key: str, _text: str) -> list[float]:
        raise _http_err(403)

    emb = CloudEmbedderChain(_entries()[:1], call_fn=fake_call)
    with caplog.at_level(logging.WARNING), pytest.raises(EmbeddingUnavailableError):
        emb.encode(["hello"])
    assert "key#2" in emb.disabled_keys
    assert "key#3" in emb.disabled_keys
    assert "key#2 disabled: HTTP_403" in caplog.text


def test_all_fail_returns_unavailable_status() -> None:
    def always_fail(_entry: EmbedEntry, _key: str, _text: str) -> list[float]:
        raise RuntimeError("down")

    emb = CloudEmbedderChain(_entries(), call_fn=always_fail)
    with pytest.raises(EmbeddingUnavailableError) as exc:
        emb.encode(["hello"])
    assert exc.value.status == "not_compared_embedding_unavailable"


def test_no_leak_masks_cohere_and_titan() -> None:
    cleaned = str(
        clean_obj({"note": "cohere.embed-multilingual-v3 and amazon.titan-embed-text-v2:0"})
    ).lower()
    assert "cohere" not in cleaned
    assert "titan" not in cleaned
    assert "amazon" not in cleaned
