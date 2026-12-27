"""Unit tests for scripts/storage_sync.py using a fake in-memory GCS bucket."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from scripts.storage_sync import LATEST_OBJECT, SNAPSHOT_PREFIX, StateSync
from src.audit.c6 import AuditEvent, AuditLog


class NotFound(Exception):
    pass


class PreconditionFailed(Exception):
    pass


class FakeBlob:
    def __init__(self, bucket: FakeBucket, name: str) -> None:
        self._bucket = bucket
        self.name = name
        self.generation = 0

    def download_as_bytes(self) -> bytes:
        if self._bucket.fail_download:
            raise RuntimeError("boom")
        if self.name not in self._bucket.objects:
            raise NotFound(self.name)
        data, gen = self._bucket.objects[self.name]
        self.generation = gen
        return data

    def reload(self) -> None:
        if self.name not in self._bucket.objects:
            raise NotFound(self.name)
        _, gen = self._bucket.objects[self.name]
        self.generation = gen

    def upload_from_file(self, fh, content_type: str | None = None) -> None:  # noqa: ARG002
        self._bucket._put(self.name, fh.read())
        self.generation = self._bucket.objects[self.name][1]

    def upload_from_string(
        self,
        data: bytes | str,
        content_type: str | None = None,  # noqa: ARG002
        if_generation_match: int | None = None,
    ) -> None:
        current_gen = self._bucket.objects.get(self.name, (b"", 0))[1]
        if if_generation_match is not None and current_gen != if_generation_match:
            raise PreconditionFailed(f"expected {if_generation_match}, got {current_gen}")
        raw = data.encode("utf-8") if isinstance(data, str) else data
        self._bucket._put(self.name, raw)
        self.generation = self._bucket.objects[self.name][1]

    def delete(self) -> None:
        self._bucket.objects.pop(self.name, None)


class FakeBucket:
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, int]] = {}
        self.gen_seq = 0
        self.fail_download = False

    def _put(self, name: str, data: bytes) -> None:
        self.gen_seq += 1
        self.objects[name] = (data, self.gen_seq)

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self, name)

    def list_blobs(self, prefix: str = "") -> list[FakeBlob]:
        out = []
        for name, (_, gen) in self.objects.items():
            if name.startswith(prefix):
                b = FakeBlob(self, name)
                b.generation = gen
                out.append(b)
        return out


def test_round_trip_and_audit_chain_preserved(tmp_path: Path) -> None:
    bucket = FakeBucket()
    src_dir = tmp_path / "src"
    src_dir.mkdir()

    # Create a real C6 audit DB with two chained events
    audit_db = src_dir / "issues_audit.db"
    alog = AuditLog(db_path=audit_db)
    alog.append(AuditEvent(trace_id="t1", actor="test", action="create", outcome="ok", payload={"k": "v1"}))
    alog.append(AuditEvent(trace_id="t1", actor="test", action="update", outcome="ok", payload={"k": "v2"}))
    alog.close()

    # Excluded files must not be packed
    (src_dir / "supervisor.heartbeat").write_text("123", encoding="utf-8")
    (src_dir / ".health").write_text("ok", encoding="utf-8")
    (src_dir / "notes.jsonl").write_text(json.dumps({"ok": True}) + "\n", encoding="utf-8")

    # Plain SQLite DB copied via backup()
    rules_db = src_dir / "rules.sqlite3"
    con = sqlite3.connect(rules_db)
    con.execute("CREATE TABLE r (id TEXT PRIMARY KEY)")
    con.execute("INSERT INTO r VALUES ('R-1')")
    con.commit()
    con.close()

    saver = StateSync(bucket=bucket, data_dir=src_dir, revision="rev1")
    snap = saver.save_if_changed(force=True)
    assert snap is not None and snap.startswith(SNAPSHOT_PREFIX)
    assert LATEST_OBJECT in bucket.objects

    dst_dir = tmp_path / "dst"
    restorer = StateSync(bucket=bucket, data_dir=dst_dir, revision="rev2")
    assert restorer.restore() is True
    assert (dst_dir / "notes.jsonl").is_file()
    assert not (dst_dir / "supervisor.heartbeat").exists()
    assert not (dst_dir / ".health").exists()

    # Verify audit chain intact after restore
    restored_log = AuditLog(db_path=dst_dir / "issues_audit.db")
    try:
        assert restored_log.verify_chain() is True
    finally:
        restored_log.close()


def test_restore_empty_bucket_starts_fresh_and_download_error_raises(tmp_path: Path) -> None:
    bucket = FakeBucket()
    sync = StateSync(bucket=bucket, data_dir=tmp_path / "data")
    assert sync.restore() is False

    bucket.fail_download = True
    with pytest.raises(RuntimeError, match="boom"):
        sync.restore()


def test_lost_precondition_disables_further_saves(tmp_path: Path) -> None:
    bucket = FakeBucket()
    d1 = tmp_path / "d1"
    d1.mkdir()
    (d1 / "a.txt").write_text("one", encoding="utf-8")

    s1 = StateSync(bucket=bucket, data_dir=d1, revision="rev1")
    assert s1.restore() is False
    assert s1.save_if_changed(force=True) is not None

    # Another instance takes over and updates LATEST
    bucket.blob(LATEST_OBJECT).upload_from_string(b"snapshots/newer.tar.gz")

    (d1 / "a.txt").write_text("two", encoding="utf-8")
    assert s1.save_if_changed(force=True) is None
    assert s1.disabled is True
    assert bucket.blob(LATEST_OBJECT).download_as_bytes() == b"snapshots/newer.tar.gz"


def test_prune_keeps_latest_and_newest_50(tmp_path: Path) -> None:
    bucket = FakeBucket()
    for i in range(55):
        bucket._put(f"{SNAPSHOT_PREFIX}20261227T00{i:02d}00Z-r.tar.gz", b"x")
    oldest = f"{SNAPSHOT_PREFIX}20261227T000000Z-r.tar.gz"
    sync = StateSync(bucket=bucket, data_dir=tmp_path, keep_snapshots=50)
    deleted = sync.prune_old_snapshots(current_latest=oldest)
    assert deleted == 4
    assert oldest in bucket.objects
