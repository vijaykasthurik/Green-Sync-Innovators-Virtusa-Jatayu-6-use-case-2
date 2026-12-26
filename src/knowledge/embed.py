"""Cloud embedding chain (no local model server required).

Order (per preflight verified 2026-12-25 in ap-south-1):
  1. embed_primary   (1024-dim, multilingual EN/HI/TA, Bedrock invoke)
  2. embed_secondary (1024-dim, 8k tokens, Bedrock invoke)
Note: OpenTyphoon returned HTTP 404 (no embeddings endpoint) and NVIDIA NIM returned
HTTP 410/404/400 (all listed embedding endpoints deprecated/unavailable), so both are
honestly omitted from the active chain.

Guarantees:
- Never mixes vectors from different model aliases in one comparison.
- Caches strictly by (text_hash, model_alias).
- Disables keys on HTTP 401/403 (logged masked as key#N disabled: <error>).
- Raises EmbeddingUnavailableError (status: not_compared_embedding_unavailable) if all fail.
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import random
import threading
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

_MODELS_TOML = Path(__file__).resolve().parents[2] / "config" / "models.toml"


class Embedder(Protocol):
    @property
    def backend_id(self) -> str: ...
    def encode(self, texts: list[str]) -> list[list[float]]: ...


class EmbeddingUnavailableError(RuntimeError):
    """Raised when every embedding provider in the chain fails."""

    status = "not_compared_embedding_unavailable"


@dataclass(frozen=True)
class EmbedEntry:
    alias: str
    provider: str
    model: str
    kind: str  # "cohere_invoke" | "titan_invoke"
    dim: int
    keys: tuple[int, ...]
    timeout_s: float = 15.0


def load_embed_chain(path: Path | None = None) -> list[EmbedEntry]:
    cfg_path = path or _MODELS_TOML
    data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    emb = data.get("embed") or {}
    raw_chain = emb.get("chain") or []
    out: list[EmbedEntry] = []
    for item in raw_chain:
        out.append(
            EmbedEntry(
                alias=str(item["alias"]),
                provider=str(item["provider"]),
                model=str(item["model"]),
                kind=str(item.get("kind", "titan_invoke")),
                dim=int(item.get("dim", 1024)),
                keys=tuple(int(k) for k in item.get("keys", [2, 3, 5])),
                timeout_s=float(item.get("timeout_s", 15.0)),
            )
        )
    return out


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def resolve_bedrock_region(key_idx: int | None = None) -> str:
    """Resolve AWS region for a Bedrock key index (per-key override > global > ap-south-1)."""
    if key_idx is not None:
        per_key = os.environ.get(f"BEDROCK_REGION_{key_idx}", "").strip()
        if per_key:
            return per_key
    return os.environ.get("BEDROCK_REGION", "ap-south-1").strip() or "ap-south-1"


def _call_bedrock_embed(
    entry: EmbedEntry, api_key: str, text: str, *, key_idx: int | None = None
) -> list[float]:
    region = resolve_bedrock_region(key_idx)
    url = f"https://bedrock-runtime.{region}.amazonaws.com/model/{entry.model}/invoke"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    if entry.kind == "cohere_invoke":
        body: dict[str, Any] = {
            "texts": [text],
            "input_type": "search_document",
            "truncate": "END",
        }
    else:
        body = {
            "inputText": text,
            "dimensions": entry.dim,
            "normalize": True,
        }
    resp = httpx.post(url, headers=headers, json=body, timeout=entry.timeout_s)
    if resp.status_code != 200:
        raise httpx.HTTPStatusError(
            f"HTTP {resp.status_code}", request=resp.request, response=resp
        )
    data = resp.json()
    if entry.kind == "cohere_invoke":
        embs = data.get("embeddings") or []
        vec = list(embs[0]) if embs else []
    else:
        vec = list(data.get("embedding") or [])
    if len(vec) != entry.dim:
        raise ValueError(f"Expected dim={entry.dim} for {entry.alias}, got {len(vec)}")
    return [float(x) for x in vec]


class CloudEmbedderChain:
    """Multi-model, multi-key cloud embedding chain with per-model cache & one-model-per-run."""

    def __init__(
        self,
        chain: list[EmbedEntry] | None = None,
        *,
        call_fn: Any | None = None,
    ) -> None:
        self.chain = chain if chain is not None else load_embed_chain()
        self._call_fn = call_fn or _call_bedrock_embed
        self._lock = threading.Lock()
        self._disabled_keys: set[str] = set()
        self._cache: dict[tuple[str, str], list[float]] = {}
        self.active_alias: str | None = self.chain[0].alias if self.chain else None
        self.active_dim: int = self.chain[0].dim if self.chain else 1024
        self.used_fallback: bool = False
        self.cache_hits: int = 0
        self.live_calls: int = 0

    @property
    def backend_id(self) -> str:
        alias = self.active_alias or "embed_unavailable"
        return f"cloud:{alias}:dim={self.active_dim}"

    @property
    def disabled_keys(self) -> set[str]:
        with self._lock:
            return set(self._disabled_keys)

    def _encode_one_with_entry(self, entry: EmbedEntry, text: str) -> list[float]:
        th = _text_hash(text)
        ck = (th, entry.alias)
        with self._lock:
            cached = self._cache.get(ck)
        if cached is not None:
            self.cache_hits += 1
            return list(cached)

        last_exc: Exception | None = None
        for key_idx in entry.keys:
            klabel = f"key#{key_idx}"
            if klabel in self.disabled_keys:
                continue
            api_key = os.environ.get(f"BEDROCK_API_KEY_{key_idx}", "").strip()
            if not api_key and self._call_fn is _call_bedrock_embed:
                with self._lock:
                    self._disabled_keys.add(klabel)
                log.warning("%s disabled: MissingEnvKey", klabel)
                continue
            for attempt in range(2):
                try:
                    self.live_calls += 1
                    vec = (
                        self._call_fn(entry, api_key, text, key_idx=key_idx)
                        if self._call_fn is _call_bedrock_embed
                        else self._call_fn(entry, api_key, text)
                    )
                    if len(vec) != entry.dim:
                        raise ValueError(
                            f"Dimension mismatch for {entry.alias}: "
                            f"expected {entry.dim}, got {len(vec)}"
                        )
                    with self._lock:
                        self._cache[ck] = list(vec)
                    return vec
                except httpx.HTTPStatusError as exc:
                    code = exc.response.status_code if exc.response is not None else 0
                    last_exc = exc
                    if code in (401, 403):
                        with self._lock:
                            self._disabled_keys.add(klabel)
                        log.warning("%s disabled: HTTP_%s", klabel, code)
                        break
                    if code == 429 and attempt == 0:
                        time.sleep(min(2.0, 0.5 + random.uniform(0.0, 0.3)))
                        continue
                    break
                except Exception as exc:
                    last_exc = exc
                    if attempt == 0:
                        time.sleep(0.2)
                        continue
                    break
        raise RuntimeError(f"All keys failed for {entry.alias}: {last_exc}")

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Encode all texts using ONE model alias; if it fails mid-run, re-encode ALL texts."""
        if not texts:
            return []
        if not self.chain:
            raise EmbeddingUnavailableError(
                "not_compared_embedding_unavailable: no embedding provider available"
            )
        start_idx = 0
        if self.active_alias is not None:
            for i, e in enumerate(self.chain):
                if e.alias == self.active_alias:
                    start_idx = i
                    break

        errors: list[str] = []
        for idx in range(start_idx, len(self.chain)):
            entry = self.chain[idx]
            try:
                if len(texts) > 1:
                    from concurrent.futures import ThreadPoolExecutor

                    with ThreadPoolExecutor(max_workers=min(4, len(texts))) as pool:
                        vecs = list(pool.map(lambda t: self._encode_one_with_entry(entry, t), texts))
                else:
                    vecs = [self._encode_one_with_entry(entry, t) for t in texts]
                if idx > 0:
                    self.used_fallback = True
                self.active_alias = entry.alias
                self.active_dim = entry.dim
                return vecs
            except Exception as exc:
                errors.append(f"{entry.alias}: {exc}")
                continue
        raise EmbeddingUnavailableError(
            "not_compared_embedding_unavailable: no embedding provider available ("
            + "; ".join(errors)
            + ")"
        )

    def metadata(self) -> dict[str, Any]:
        return {
            "embed_model_alias": self.active_alias,
            "embed_dim": self.active_dim,
            "embed_used_fallback": self.used_fallback,
            "embed_cache_hits": self.cache_hits,
            "embed_live_calls": self.live_calls,
        }


class DeterministicTestEmbedder:
    """Fast local bag-of-tokens hashing embedder for offline unit tests (zero network)."""

    def __init__(self, dim: int = 128) -> None:
        self.dim = dim

    @property
    def backend_id(self) -> str:
        return f"deterministic-test:{self.dim}"

    def encode(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dim
            for tok in text.lower().split():
                h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
                vec[h % self.dim] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append([x / norm for x in vec])
        return out
