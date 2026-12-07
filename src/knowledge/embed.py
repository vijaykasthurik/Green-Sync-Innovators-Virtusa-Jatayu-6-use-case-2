import hashlib
import math
import os
from pathlib import Path
from typing import Protocol

import httpx

from config.settings import settings


class Embedder(Protocol):
    @property
    def backend_id(self) -> str: ...
    def encode(self, texts: list[str]) -> list[list[float]]: ...


def get_hf_cache_dir() -> Path:
    cache_dir = (settings.storage_dir / "hf_cache").resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


class LocalBGEEmbedder:
    """Local BAAI/bge-m3 embedder via sentence-transformers (never sends text to an API)."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-m3",
        *,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self.local_files_only = local_files_only
        self._model = None

    @property
    def backend_id(self) -> str:
        return f"sentence-transformers:{self.model_name}"

    def _load(self):
        if self._model is None:
            hf_cache = str(get_hf_cache_dir())
            os.environ["HF_HOME"] = hf_cache
            os.environ["HF_HUB_CACHE"] = hf_cache
            os.environ["SENTENCE_TRANSFORMERS_HOME"] = hf_cache
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(
                self.model_name,
                cache_folder=hf_cache,
                local_files_only=self.local_files_only,
            )
        return self._model

    def encode(self, texts: list[str]) -> list[list[float]]:
        model = self._load()
        vecs = model.encode(texts, normalize_embeddings=True)
        return [v.tolist() for v in vecs]


class OllamaLocalEmbedder:
    """Local Ollama embeddings over loopback (zero external network, policy text stays local)."""

    def __init__(
        self,
        model_name: str = "bge-m3",
        *,
        base_url: str | None = None,
    ) -> None:
        self.model_name = model_name
        raw_base = base_url or settings.ollama_base_url
        self.api_root = raw_base.removesuffix("/v1").rstrip("/")

    @property
    def backend_id(self) -> str:
        return f"ollama:{self.model_name}"

    def encode(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.api_root}/api/embed"
        try:
            resp = httpx.post(
                url,
                json={"model": self.model_name, "input": texts},
                timeout=30.0,
            )
            resp.raise_for_status()
        except httpx.ConnectError as exc:
            raise RuntimeError(
                f"Cannot connect to local Ollama at {self.api_root}. "
                "Start Ollama (`ollama serve`) before generating local embeddings."
            ) from exc
        except httpx.TimeoutException as exc:
            raise RuntimeError(
                f"Local Ollama embedding request timed out at {url} for model '{self.model_name}'."
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text if exc.response is not None else str(exc)
            raise RuntimeError(
                f"Local Ollama rejected model '{self.model_name}' "
                f"(HTTP {exc.response.status_code}): {detail}. "
                f"Ensure it is pulled (`ollama pull {self.model_name}`)."
            ) from exc
        data = resp.json()
        return data["embeddings"]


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
