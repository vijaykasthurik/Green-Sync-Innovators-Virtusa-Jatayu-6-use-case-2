"""Durable Postgres BYTEA blob storage for raw PDFs (run uploads and policy PDFs).

Ensures nothing needed after a container restart depends solely on local disk.
When ``DATABASE_URL`` is not Postgres, calls become safe no-ops / return ``None``.
"""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path

from src.db.connection import connect_postgres_with_retry, is_postgres, normalize_pg_url


def run_pdf_key(run_id: str) -> str:
    return f"runs/{run_id}/upload.pdf"


def policy_pdf_key(sha256: str) -> str:
    return f"policies/{sha256}/policy.pdf"


def put_blob(
    object_key: str,
    data: bytes,
    *,
    content_type: str = "application/pdf",
    url: str | None = None,
) -> bool:
    raw = url if url is not None else os.environ.get("DATABASE_URL", "")
    if not is_postgres(raw):
        return False
    digest = hashlib.sha256(data).hexdigest()
    now = datetime.now(UTC).isoformat()
    with connect_postgres_with_retry(normalize_pg_url(raw)) as con:
        con.execute(
            """
            INSERT INTO blob_objects
                (object_key, sha256, content_type, size_bytes, data, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (object_key) DO NOTHING
            """,
            (object_key, digest, content_type, len(data), data, now),
        )
        con.commit()
    return True


def get_blob(object_key: str, *, url: str | None = None) -> bytes | None:
    raw = url if url is not None else os.environ.get("DATABASE_URL", "")
    if not is_postgres(raw):
        return None
    with connect_postgres_with_retry(normalize_pg_url(raw)) as con:
        row = con.execute(
            "SELECT data FROM blob_objects WHERE object_key = %s",
            (object_key,),
        ).fetchone()
    if row is None or row[0] is None:
        return None
    return bytes(row[0])


def has_blob(object_key: str, *, url: str | None = None) -> bool:
    raw = url if url is not None else os.environ.get("DATABASE_URL", "")
    if not is_postgres(raw):
        return False
    with connect_postgres_with_retry(normalize_pg_url(raw)) as con:
        row = con.execute(
            "SELECT 1 FROM blob_objects WHERE object_key = %s LIMIT 1",
            (object_key,),
        ).fetchone()
    return row is not None


def materialize_blob(object_key: str, dest: Path, *, url: str | None = None) -> bool:
    """Write a stored blob to ``dest`` if not already present on disk."""
    if dest.is_file():
        return True
    data = get_blob(object_key, url=url)
    if data is None:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return True
