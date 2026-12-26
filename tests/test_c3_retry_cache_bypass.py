"""Regression tests for C3 retry cache bypass and HybridIndex query prefetch batching."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.agents.a1_extractor import A1Extractor
from src.agents.client import LLMClient
from src.agents.base import ModelConfig
from src.contracts.clause import Clause
from src.contracts.enums import DocType
from src.knowledge.index import HybridIndex


class _CountingFakeTransport:
    def __init__(self, payloads: list[str]) -> None:
        self._payloads = list(payloads)
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **_: Any) -> Any:
        self.calls += 1
        text = self._payloads.pop(0) if self._payloads else '{"obligations":[]}'

        class _Usage:
            prompt_tokens = 10
            completion_tokens = 10
            total_tokens = 20

        class _Msg:
            content = text

        class _Choice:
            message = _Msg()

        class _Resp:
            choices = [_Choice()]
            usage = _Usage()

        return _Resp()


def test_c3_retry_bypasses_llm_cache_even_when_warm(tmp_path: Path) -> None:
    cfg = ModelConfig(
        slot="a1",
        provider="bedrock",
        model="fake-model-a1",
        base_url="https://example.invalid",
        api_key_env="DUMMY_KEY",
    )
    fake = _CountingFakeTransport(
        ['{"obligations":[]}', '{"obligations":[]}', '{"obligations":[]}']
    )
    client = LLMClient(
        slot="a1",
        config=cfg,
        client=fake,
        cache_dir=tmp_path / "llm_cache",
        use_cache=True,
    )
    a1 = A1Extractor(client)
    clause = Clause(
        clause_id="DOC::1",
        document_id="DOC",
        text="Banks shall report MSE loans within 7 days.",
        char_start=0,
        char_end=43,
        heading_path=["Sec 1"],
        fragments=[],
        page_start=1,
        page_end=1,
    )
    hint = "attempt=0: conflicts=1, only_a1=[0], only_a2=[0]"

    # First call populates cache
    a1.run([clause], disagreement_hint=hint)
    assert fake.calls == 1

    # Normal call hits cache
    a1.run([clause], disagreement_hint=hint)
    assert fake.calls == 1

    # C3 retry passes use_cache=False -> MUST bypass warm cache
    a1.run([clause], disagreement_hint=hint, use_cache=False)
    assert fake.calls == 2


class _CountingEmbedder:
    backend_id = "test:dim=4"

    def __init__(self) -> None:
        self.encode_calls = 0
        self.last_batch_size = 0

    def encode(self, texts: list[str]) -> list[list[float]]:
        self.encode_calls += 1
        self.last_batch_size = len(texts)
        return [[1.0, 0.0, 0.0, 0.0] for _ in texts]


def test_hybrid_index_prefetch_batches_queries() -> None:
    from src.contracts.clause import ClauseRegistry

    emb = _CountingEmbedder()
    idx = HybridIndex(db_path=":memory:", embedder=emb)
    reg = ClauseRegistry(
        document_id="POL",
        clauses=[
            Clause(
                clause_id="POL::1",
                document_id="POL",
                text="Collateral free MSE loan up to 20 lakh.",
                char_start=0,
                char_end=39,
                heading_path=["9"],
                fragments=[],
                page_start=1,
                page_end=1,
            )
        ],
        full_text="Collateral free MSE loan up to 20 lakh.",
    )
    idx.add(reg, DocType.POLICY)
    assert emb.encode_calls == 1

    queries = ["collateral free", "mse loans", "board review"]
    idx.prefetch_queries(queries)
    assert emb.encode_calls == 2
    assert emb.last_batch_size == 3

    for q in queries:
        idx.search(q, k=1, kind=DocType.POLICY)
    # Zero extra encode calls during search()
    assert emb.encode_calls == 2
    idx.close()
