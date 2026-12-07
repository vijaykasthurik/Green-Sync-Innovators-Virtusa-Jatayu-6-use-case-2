from datetime import UTC, datetime, timedelta

from src.audit.c6 import AuditEvent, AuditLog
from src.orchestrator.queue import SpanQueue


class Watchdog:
    """Detects spans stuck IN_PROGRESS past a threshold and marks them BLOCKED."""

    def __init__(self, timeout_seconds: float = 300.0) -> None:
        self.timeout_seconds = timeout_seconds

    def sweep(
        self,
        queue: SpanQueue,
        *,
        audit_log: AuditLog | None = None,
        now: datetime | None = None,
    ) -> list[str]:
        ref = now or datetime.now(UTC)
        cutoff = ref - timedelta(seconds=self.timeout_seconds)
        blocked_ids: list[str] = []

        for entry in queue.in_progress_spans():
            started = entry.started_at or entry.updated_at
            if started <= cutoff:
                reason = (
                    f"Watchdog timeout: span {entry.envelope.span_id} stayed IN_PROGRESS "
                    f"beyond {self.timeout_seconds}s"
                )
                queue.mark_blocked(entry.envelope.span_id, reason)
                blocked_ids.append(entry.envelope.span_id)
                if audit_log is not None:
                    audit_log.append(
                        AuditEvent(
                            trace_id=entry.envelope.trace_id,
                            span_id=entry.envelope.span_id,
                            actor="watchdog",
                            action="stuck_span_blocked",
                            outcome="BLOCKED",
                            payload={"reason": reason},
                        )
                    )
        return blocked_ids
