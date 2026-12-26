"""Regression test: concurrent AuditLog.append() must never fork prev_event_hash."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.audit.c6 import AuditEvent, AuditLog


def test_concurrent_audit_append_preserves_chain(tmp_path: Path) -> None:
    log = AuditLog(tmp_path / "audit.db")

    def _worker(i: int) -> str:
        return log.append(
            AuditEvent(
                trace_id="trace-concurrent",
                span_id=f"s-{i}",
                actor="A1",
                action="extract",
                outcome="ok",
                payload={"idx": i},
            )
        )

    with ThreadPoolExecutor(max_workers=8) as ex:
        hashes = list(ex.map(_worker, range(200)))

    assert len(set(hashes)) == 200
    events = log.list_events("trace-concurrent")
    assert len(events) == 200
    prev_hashes = [e["prev_event_hash"] for e in events]
    assert len(set(prev_hashes)) == 200
    assert log.verify_chain() is True
    log.close()
