"""Cloud embedding chain tests replacing legacy Ollama/local embedder tests."""

from __future__ import annotations

import math
import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

from src.contracts.enums import DocType
from src.knowledge.embed import (
    CloudEmbedderChain,
    DeterministicTestEmbedder,
    EmbeddingUnavailableError,
    EmbedEntry,
)
from src.knowledge.index import HybridIndex
from tests.fixtures import load_registry

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def test_deterministic_test_embedder_is_repeatable() -> None:
    emb = DeterministicTestEmbedder(dim=128)
    v1 = emb.encode(["Collateral free loan limit is 20 lakh."])
    v2 = emb.encode(["Collateral free loan limit is 20 lakh."])
    assert len(v1[0]) == 128
    assert all(math.isfinite(x) for x in v1[0])
    assert v1 == v2


def test_cloud_chain_uses_one_model_and_falls_back_cleanly() -> None:
    entries = [
        EmbedEntry(
            alias="embed_primary",
            provider="bedrock",
            model="m1",
            kind="cohere_invoke",
            dim=4,
            keys=(2,),
        ),
        EmbedEntry(
            alias="embed_secondary",
            provider="bedrock",
            model="m2",
            kind="titan_invoke",
            dim=4,
            keys=(2,),
        ),
    ]

    def fake(entry: EmbedEntry, _key: str, _text: str) -> list[float]:
        if entry.alias == "embed_primary":
            raise RuntimeError("primary down")
        return [0.5, 0.5, 0.5, 0.5]

    emb = CloudEmbedderChain(entries, call_fn=fake)
    vecs = emb.encode(["a", "b"])
    assert len(vecs) == 2
    assert emb.active_alias == "embed_secondary"
    assert emb.used_fallback is True


def test_cloud_chain_all_fail_raises_unavailable_status() -> None:
    entries = [
        EmbedEntry(
            alias="embed_primary",
            provider="bedrock",
            model="m1",
            kind="cohere_invoke",
            dim=4,
            keys=(2,),
        ),
    ]
    emb = CloudEmbedderChain(
        entries, call_fn=lambda *_: (_ for _ in ()).throw(RuntimeError("down"))
    )
    with pytest.raises(EmbeddingUnavailableError, match="not_compared_embedding_unavailable"):
        emb.encode(["hello"])


@pytest.mark.live
def test_live_cloud_embed_hybrid_index_persistence_and_retrieval(tmp_path: Path) -> None:
    if not os.environ.get("BEDROCK_API_KEY_2"):
        pytest.skip("Cloud embedding key not set in environment")
    emb = CloudEmbedderChain()
    v1 = emb.encode(["Collateral free loan limit for MSEs is ₹20 lakh."])
    v2 = emb.encode(["Collateral free loan limit for MSEs is ₹20 lakh."])
    assert len(v1[0]) == 1024
    assert all(math.isfinite(x) for x in v1[0])
    assert v1 == v2
    assert emb.cache_hits >= 1

    db_file = tmp_path / "cloud_kb.sqlite"
    reg = load_registry("kvb_msme_policy_synthetic")
    idx = HybridIndex(db_path=db_file, embedder=emb)
    idx.add(reg, DocType.POLICY)
    idx.close()

    idx_reloaded = HybridIndex(db_path=db_file, embedder=CloudEmbedderChain())
    hits = idx_reloaded.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    idx_reloaded.close()
    assert len(hits) == 3
    assert "SYNTHETIC-KVB-MSME-2026::para-9::c" in [h.clause_id for h in hits]
