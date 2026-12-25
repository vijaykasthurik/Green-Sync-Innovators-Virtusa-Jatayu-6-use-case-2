"""Hosting-safe database connection helper.

Reads ``DATABASE_URL`` exclusively from environment/config. Supports both:
- Postgres (Neon / any cloud Postgres) with ``pool_pre_ping=True`` and retry
  backoff (1s, 3s, 6s) for sleeping free-tier databases.
- SQLite (unchanged local behavior when ``DATABASE_URL`` starts with ``sqlite:``).

Never logs or prints raw connection strings.
"""

from __future__ import annotations

import os
import time
from typing import Any

RETRY_BACKOFFS_S: tuple[float, ...] = (1.0, 3.0, 6.0)


def mask_url(url: str) -> str:
    """Mask credentials in any database URL before displaying or logging."""
    if not url:
        return "<unset>"
    if url.startswith("postgres"):
        return "postgresql://***"
    if url.startswith("sqlite:"):
        return "sqlite:///***"
    return "<redacted>"


def is_postgres(url: str | None = None) -> bool:
    u = (url if url is not None else os.environ.get("DATABASE_URL", "")).strip().lower()
    return u.startswith("postgres://") or u.startswith("postgresql://")


def is_sqlite(url: str | None = None) -> bool:
    u = (url if url is not None else os.environ.get("DATABASE_URL", "")).strip().lower()
    return u.startswith("sqlite:")


def normalize_pg_url(url: str) -> str:
    """Ensure SQLAlchemy/psycopg compatibility for postgres:// URLs."""
    u = url.strip()
    if u.startswith("postgres://"):
        u = "postgresql://" + u[len("postgres://") :]
    return u


def connect_postgres_with_retry(
    url: str | None = None,
    *,
    backoffs: tuple[float, ...] = RETRY_BACKOFFS_S,
) -> Any:
    """Open a psycopg connection with backoff retries (1s, 3s, 6s)."""
    import psycopg  # type: ignore[import-not-found]

    raw = (url if url is not None else os.environ.get("DATABASE_URL", "")).strip()
    if not is_postgres(raw):
        raise ValueError("DATABASE_URL must be a postgres:// or postgresql:// URL.")
    target = normalize_pg_url(raw)
    last_exc: BaseException | None = None
    for attempt in range(len(backoffs) + 1):
        try:
            return psycopg.connect(target)
        except Exception as exc:
            last_exc = exc
            if attempt >= len(backoffs):
                break
            time.sleep(backoffs[attempt])
    assert last_exc is not None
    raise last_exc


def make_engine(url: str | None = None) -> Any:
    """Create a SQLAlchemy engine with pool_pre_ping=True for Postgres."""
    from sqlalchemy import create_engine

    raw = (url if url is not None else os.environ.get("DATABASE_URL", "")).strip()
    if is_postgres(raw):
        pg_url = normalize_pg_url(raw)
        if pg_url.startswith("postgresql://"):
            pg_url = "postgresql+psycopg://" + pg_url[len("postgresql://") :]
        return create_engine(pg_url, pool_pre_ping=True, future=True)
    return create_engine(raw or "sqlite:///storage/pipeline.db", future=True)


def files_dir() -> str:
    """Return configured FILES_DIR for large binaries (PDFs, page images, OCR crops)."""
    return os.environ.get("FILES_DIR", "").strip() or "storage/api/runs"
