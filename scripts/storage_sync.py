"""GCS snapshot sync for local SQLite/JSONL/PDF state under API_DATA_DIR.

SQLite must never run directly on a Cloud Storage FUSE mount. Instead, this module:
  - Restores the latest tar.gz snapshot from gs://<STATE_BUCKET>/LATEST before startup.
  - Snapshots local state every 30s when changed (using SQLite's online backup() API).
  - Updates LATEST using a generation precondition so an old revision cannot overwrite newer state.
  - Retains the newest 50 snapshots while never deleting the snapshot named by LATEST.

If STATE_BUCKET is unset or empty, all operations are no-ops.
"""

from __future__ import annotations

import hashlib
import io
import logging
import os
import shutil
import sqlite3
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("storage_sync")

LATEST_OBJECT = "LATEST"
SNAPSHOT_PREFIX = "snapshots/"
KEEP_SNAPSHOTS = 50
EXCLUDE_EXACT = {"supervisor.heartbeat", ".health"}
EXCLUDE_DIRS = {"__pycache__", ".cache", "llm_cache", "ocr_cache"}
EXCLUDE_SUFFIXES = ("-wal", "-shm", ".tmp")
SQLITE_SUFFIXES = (".db", ".sqlite3")


class PreconditionLostError(RuntimeError):
    """Raised when another instance updated LATEST before us."""


def _is_excluded(rel_path: Path) -> bool:
    parts = rel_path.parts
    if any(p in EXCLUDE_DIRS for p in parts):
        return True
    name = rel_path.name
    if name in EXCLUDE_EXACT:
        return True
    if name.endswith(EXCLUDE_SUFFIXES):
        return True
    # Exclude runs/*/heartbeat
    if len(parts) >= 3 and parts[0] == "runs" and name == "heartbeat":
        return True
    return False


def compute_state_digest(data_dir: Path) -> str:
    """Compute a fast metadata digest (rel path, size, mtime_ns) of tracked files."""
    if not data_dir.is_dir():
        return ""
    h = hashlib.sha256()
    entries: list[tuple[str, int, int]] = []
    for p in data_dir.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(data_dir)
        if _is_excluded(rel):
            continue
        try:
            st = p.stat()
        except OSError:
            continue
        entries.append((rel.as_posix(), st.st_size, st.st_mtime_ns))
    entries.sort()
    for rel_s, size, mtime_ns in entries:
        h.update(f"{rel_s}:{size}:{mtime_ns}\n".encode("utf-8"))
    return h.hexdigest()


def _copy_sqlite_safe(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_uri = f"file:{src.as_posix()}?mode=ro"
    src_con = sqlite3.connect(src_uri, uri=True, timeout=10.0)
    try:
        dst_con = sqlite3.connect(str(dst), timeout=10.0)
        try:
            src_con.backup(dst_con)
        finally:
            dst_con.close()
    finally:
        src_con.close()


def create_snapshot_archive(data_dir: Path, out_tar_gz: Path) -> int:
    """Build a tar.gz snapshot of data_dir using SQLite backup() for DB files.

    Returns the number of files included in the archive.
    """
    count = 0
    with tempfile.TemporaryDirectory(prefix="vincara-snap-") as tmp_s:
        tmp_dir = Path(tmp_s)
        if data_dir.is_dir():
            for p in sorted(data_dir.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(data_dir)
                if _is_excluded(rel):
                    continue
                dst = tmp_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if p.name.endswith(SQLITE_SUFFIXES):
                    _copy_sqlite_safe(p, dst)
                else:
                    shutil.copy2(p, dst)
                count += 1
        out_tar_gz.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(out_tar_gz, "w:gz") as tf:
            for p in sorted(tmp_dir.rglob("*")):
                if p.is_file():
                    tf.add(p, arcname=p.relative_to(tmp_dir).as_posix())
    return count


def extract_snapshot_archive(archive_path: Path, data_dir: Path) -> int:
    """Safely unpack a tar.gz snapshot into data_dir."""
    data_dir.mkdir(parents=True, exist_ok=True)
    root = data_dir.resolve()
    count = 0
    with tarfile.open(archive_path, "r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            target = (data_dir / member.name).resolve()
            if root not in target.parents and target != root:
                raise RuntimeError(f"Unsafe path in snapshot archive: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            count += 1
    return count


def _is_not_found(exc: BaseException) -> bool:
    return type(exc).__name__ in ("NotFound", "FileNotFoundError")


def _is_precondition_failed(exc: BaseException) -> bool:
    return type(exc).__name__ in ("PreconditionFailed",)


def make_gcs_bucket(bucket_name: str) -> Any:
    """Return a google.cloud.storage.Bucket for bucket_name."""
    from google.cloud import storage  # type: ignore[import-not-found]

    client = storage.Client()
    return client.bucket(bucket_name)


@dataclass
class StateSync:
    bucket: Any
    data_dir: Path
    revision: str = "local"
    keep_snapshots: int = KEEP_SNAPSHOTS
    latest_generation: int | None = None
    last_digest: str = ""
    disabled: bool = False

    def restore(self) -> bool:
        """Restore the latest snapshot from bucket into data_dir.

        Returns True if a snapshot was restored, False if the bucket has no LATEST object yet.
        Raises on any other error so the container never starts with empty state after a failure.
        """
        latest_blob = self.bucket.blob(LATEST_OBJECT)
        try:
            raw = latest_blob.download_as_bytes()
            latest_blob.reload()
            self.latest_generation = int(latest_blob.generation or 0)
        except Exception as exc:
            if _is_not_found(exc):
                log.info("No %s object found in bucket; starting fresh.", LATEST_OBJECT)
                self.latest_generation = 0
                self.last_digest = compute_state_digest(self.data_dir)
                return False
            log.error("Failed to download %s from state bucket: %s", LATEST_OBJECT, type(exc).__name__)
            raise

        snap_name = raw.decode("utf-8").strip()
        if not snap_name:
            raise RuntimeError(f"{LATEST_OBJECT} object is empty")

        snap_blob = self.bucket.blob(snap_name)
        with tempfile.TemporaryDirectory(prefix="vincara-restore-") as tmp_s:
            archive = Path(tmp_s) / "snapshot.tar.gz"
            snap_bytes = snap_blob.download_as_bytes()
            archive.write_bytes(snap_bytes)
            count = extract_snapshot_archive(archive, self.data_dir)

        self.last_digest = compute_state_digest(self.data_dir)
        log.info("Restored %d file(s) from %s (generation=%s)", count, snap_name, self.latest_generation)
        return True

    def save_if_changed(self, *, force: bool = False) -> str | None:
        """Save a new snapshot if local state changed (or force=True).

        Returns the uploaded snapshot object name, or None if skipped/disabled.
        """
        if self.disabled:
            return None
        digest = compute_state_digest(self.data_dir)
        if not force and digest == self.last_digest:
            return None

        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safe_rev = "".join(c if c.isalnum() or c in "-_" else "-" for c in self.revision)[:32] or "rev"
        snap_name = f"{SNAPSHOT_PREFIX}{ts}-{safe_rev}.tar.gz"

        with tempfile.TemporaryDirectory(prefix="vincara-save-") as tmp_s:
            archive = Path(tmp_s) / "snapshot.tar.gz"
            count = create_snapshot_archive(self.data_dir, archive)
            if count == 0 and not force:
                self.last_digest = digest
                return None
            payload = archive.read_bytes()

        snap_blob = self.bucket.blob(snap_name)
        snap_blob.upload_from_file(io.BytesIO(payload), content_type="application/gzip")

        latest_blob = self.bucket.blob(LATEST_OBJECT)
        expected_gen = 0 if self.latest_generation is None else self.latest_generation
        try:
            latest_blob.upload_from_string(
                snap_name.encode("utf-8"),
                content_type="text/plain",
                if_generation_match=expected_gen,
            )
            latest_blob.reload()
            self.latest_generation = int(latest_blob.generation or 0)
        except Exception as exc:
            if _is_precondition_failed(exc):
                self.disabled = True
                log.error(
                    "Lost LATEST generation precondition (expected=%s); stopping snapshots so newer "
                    "instance state is never overwritten.",
                    expected_gen,
                )
                return None
            raise

        self.last_digest = digest
        log.info("Saved snapshot %s (%d files, generation=%s)", snap_name, count, self.latest_generation)
        self.prune_old_snapshots(current_latest=snap_name)
        return snap_name

    def prune_old_snapshots(self, *, current_latest: str) -> int:
        """Keep the newest keep_snapshots objects and never delete current_latest."""
        blobs = [b for b in self.bucket.list_blobs(prefix=SNAPSHOT_PREFIX) if b.name.endswith(".tar.gz")]
        blobs.sort(key=lambda b: b.name, reverse=True)
        keep_names = {b.name for b in blobs[: self.keep_snapshots]}
        keep_names.add(current_latest)
        deleted = 0
        for b in blobs:
            if b.name not in keep_names:
                b.delete()
                deleted += 1
        return deleted


def from_env() -> StateSync | None:
    """Build a StateSync from STATE_BUCKET / API_DATA_DIR, or None when STATE_BUCKET is unset."""
    bucket_name = os.environ.get("STATE_BUCKET", "").strip()
    if not bucket_name:
        return None
    data_dir = Path(os.environ.get("API_DATA_DIR", "storage/api"))
    revision = os.environ.get("K_REVISION", "local")
    return StateSync(bucket=make_gcs_bucket(bucket_name), data_dir=data_dir, revision=revision)
