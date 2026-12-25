"""Single factory selecting file/SQLite vs Postgres stores from DATABASE_URL."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.db.connection import is_postgres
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
    PgRunStore,
)


@dataclass(frozen=True)
class StoreBundle:
    backend: str  # "postgres" | "file"
    runs: Any
    audit: Any
    auth: Any
    embeddings: Any


def get_stores(database_url: str | None = None) -> StoreBundle:
    """Return store implementations selected exclusively from DATABASE_URL."""
    if is_postgres(database_url):
        return StoreBundle(
            backend="postgres",
            runs=PgRunStore(database_url),
            audit=PgAuditStore(database_url),
            auth=PgAuthStore(database_url),
            embeddings=PgEmbeddingStore(database_url),
        )
    return StoreBundle(
        backend="file",
        runs=FileRunStore(),
        audit=FileAuditStore(),
        auth=FileAuthStore(),
        embeddings=FileEmbeddingStore(),
    )
