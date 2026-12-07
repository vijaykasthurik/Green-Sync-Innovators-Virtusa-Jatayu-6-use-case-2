import math
import os
import sys
from pathlib import Path
from types import ModuleType

import httpx
import numpy as np
import pytest

from src.contracts.enums import DocType
from src.knowledge.embed import LocalBGEEmbedder, OllamaLocalEmbedder, get_hf_cache_dir
from src.knowledge.index import HybridIndex
from tests.fixtures import load_registry


def test_local_bge_embedder_uses_d_drive_cache_and_is_repeatable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    class _FakeST:
        def __init__(self, model_name: str, *, cache_folder: str, local_files_only: bool) -> None:
            captured["model_name"] = model_name
            captured["cache_folder"] = cache_folder
            captured["local_files_only"] = local_files_only

        def encode(self, texts: list[str], normalize_embeddings: bool = True):
            assert normalize_embeddings is True
            # Deterministic 1024-dim unit vectors (matching BAAI/bge-m3 dimension)
            out = []
            for t in texts:
                v = np.zeros(1024, dtype=np.float32)
                v[len(t) % 1024] = 1.0
                out.append(v)
            return out

    fake_mod = ModuleType("sentence_transformers")
    fake_mod.SentenceTransformer = _FakeST  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_mod)

    emb = LocalBGEEmbedder(local_files_only=True)
    v1 = emb.encode(["Collateral free loan limit is 20 lakh."])
    v2 = emb.encode(["Collateral free loan limit is 20 lakh."])

    assert len(v1[0]) == 1024
    assert all(math.isfinite(x) for x in v1[0])
    assert v1 == v2  # repeatable
    assert captured["model_name"] == "BAAI/bge-m3"
    assert captured["local_files_only"] is True
    assert str(get_hf_cache_dir()) == captured["cache_folder"]
    assert os.environ["HF_HOME"] == captured["cache_folder"]
    # Second call reuses loaded _model without re-instantiating SentenceTransformer
    assert emb._model is not None


def test_ollama_local_embedder_targets_loopback_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called: dict = {}

    class _FakeResp:
        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return {"embeddings": [[0.1, 0.2, 0.3]]}

    def _fake_post(url: str, json: dict, timeout: float):
        called["url"] = url
        called["json"] = json
        return _FakeResp()

    monkeypatch.setattr("httpx.post", _fake_post)
    emb = OllamaLocalEmbedder()
    assert emb.backend_id == "ollama:bge-m3"
    vecs = emb.encode(["test policy text"])
    assert vecs == [[0.1, 0.2, 0.3]]
    assert called["url"].startswith("http://localhost:11434")

    qwen = OllamaLocalEmbedder("qwen3-embedding:0.6b")
    assert qwen.backend_id == "ollama:qwen3-embedding:0.6b"


def test_ollama_local_embedder_handles_connection_and_model_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    req = httpx.Request("POST", "http://localhost:11434/api/embed")

    def _raise_conn(*args, **kwargs):
        raise httpx.ConnectError("refused", request=req)

    monkeypatch.setattr("httpx.post", _raise_conn)
    with pytest.raises(RuntimeError, match="Cannot connect to local Ollama"):
        OllamaLocalEmbedder("bge-m3").encode(["hello"])

    def _raise_404(*args, **kwargs):
        resp = httpx.Response(404, text='{"error":"model not found"}', request=req)
        raise httpx.HTTPStatusError("404", request=req, response=resp)

    monkeypatch.setattr("httpx.post", _raise_404)
    with pytest.raises(RuntimeError, match="ollama pull bge-m3"):
        OllamaLocalEmbedder("bge-m3").encode(["hello"])


@pytest.mark.live_ollama
def test_live_ollama_bge_m3_hybrid_index_persistence_and_retrieval(tmp_path: Path) -> None:
    try:
        tags = httpx.get("http://localhost:11434/api/tags", timeout=2.0)
        models = [m["name"] for m in tags.json().get("models", [])]
    except Exception:
        pytest.skip("Local Ollama server not reachable in this environment")
    if not any(m.startswith("bge-m3") for m in models):
        pytest.skip("Ollama bge-m3 model not installed")

    emb = OllamaLocalEmbedder("bge-m3")
    assert emb.backend_id == "ollama:bge-m3"
    v1 = emb.encode(["Collateral free loan limit for MSEs is ₹20 lakh."])
    v2 = emb.encode(["Collateral free loan limit for MSEs is ₹20 lakh."])
    assert len(v1[0]) == 1024
    assert all(math.isfinite(x) for x in v1[0])
    assert v1 == v2

    db_file = tmp_path / "bge_m3_kb.sqlite"
    reg = load_registry("kvb_msme_policy_synthetic")
    idx = HybridIndex(db_path=db_file, embedder=emb)
    idx.add(reg, DocType.POLICY)
    idx.close()

    # Reload from persisted SQLite file with a fresh HybridIndex + OllamaLocalEmbedder
    idx_reloaded = HybridIndex(db_path=db_file, embedder=OllamaLocalEmbedder("bge-m3"))
    hits = idx_reloaded.search("collateral free loan limit", k=3, kind=DocType.POLICY)
    idx_reloaded.close()

    assert len(hits) == 3
    assert all(h.embedding_backend == "ollama:bge-m3" for h in hits)
    assert "SYNTHETIC-KVB-MSME-2026::para-9::c" in [h.clause_id for h in hits]
