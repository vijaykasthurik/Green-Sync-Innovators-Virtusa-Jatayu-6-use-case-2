"""Single factory selecting file/SQLite vs Postgres stores from DATABASE_URL."""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Any

from src.db.connection import is_postgres, normalize_pg_url
from src.db.stores.file_backend import (
    FileAuditStore,
    FileAuthStore,
    FileEmbeddingStore,
    FileRunStore,
)
from src.db.stores.pg_backend import (
    PgAuditStore,
    PgAuthStore,
    PgEmbeddingStore,
    PgPolicyStore,
    PgRunStore,
)

_CACHE_LOCK = threading.Lock()
_PG_BUNDLES: dict[str, StoreBundle] = {}


@dataclass(frozen=True)
class StoreBundle:
    backend: str  # "postgres" | "file"
    runs: Any
    audit: Any
    auth: Any
    embeddings: Any
    policies: Any = None


def reset_stores() -> None:
    """Clear memoized Postgres store bundles (for tests)."""
    with _CACHE_LOCK:
        _PG_BUNDLES.clear()


def get_stores(database_url: str | None = None) -> StoreBundle:
    """Return store implementations selected exclusively from DATABASE_URL."""
    raw = (database_url if database_url is not None else os.environ.get("DATABASE_URL", "")).strip()
    if is_postgres(raw):
        key = normalize_pg_url(raw)
        with _CACHE_LOCK:
            bundle = _PG_BUNDLES.get(key)
            if bundle is None:
                bundle = StoreBundle(
                    backend="postgres",
                    runs=PgRunStore(key),
                    audit=PgAuditStore(key),
                    auth=PgAuthStore(key),
                    embeddings=PgEmbeddingStore(key),
                    policies=PgPolicyStore(key),
                )
                _PG_BUNDLES[key] = bundle
            return bundle
    return StoreBundle(
        backend="file",
        runs=FileRunStore(),
        audit=FileAuditStore(),
        auth=FileAuthStore(),
        embeddings=FileEmbeddingStore(),
        policies=None,
    )
