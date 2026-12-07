from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from src.contracts.envelope import Envelope, Response

SpanStatus = Literal["PENDING", "IN_PROGRESS", "COMPLETED", "BLOCKED", "FAILED"]


@dataclass
class SpanEntry:
    envelope: Envelope
    status: SpanStatus = "PENDING"
    response: Response | None = None
    started_at: datetime | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    retries: int = 0
    error: str | None = None


class SpanQueue:
    """In-memory span queue with idempotency key deduplication."""

    def __init__(self) -> None:
        self._spans: dict[str, SpanEntry] = {}
        self._idempotency: dict[str, Response] = {}

    def enqueue(self, envelope: Envelope) -> SpanEntry:
        if envelope.span_id in self._spans:
            return self._spans[envelope.span_id]
        entry = SpanEntry(envelope=envelope)
        self._spans[envelope.span_id] = entry
        return entry

    def get(self, span_id: str) -> SpanEntry | None:
        return self._spans.get(span_id)

    def mark_in_progress(self, span_id: str) -> None:
        entry = self._spans[span_id]
        now = datetime.now(UTC)
        entry.status = "IN_PROGRESS"
        entry.started_at = entry.started_at or now
        entry.updated_at = now

    def mark_completed(self, span_id: str, response: Response) -> None:
        entry = self._spans[span_id]
        entry.status = "COMPLETED"
        entry.response = response
        entry.updated_at = datetime.now(UTC)
        self._idempotency[entry.envelope.idempotency_key] = response

    def mark_blocked(self, span_id: str, reason: str) -> None:
        entry = self._spans[span_id]
        entry.status = "BLOCKED"
        entry.error = reason
        entry.updated_at = datetime.now(UTC)

    def execute_idempotent(
        self,
        envelope: Envelope,
        fn: Callable[[Envelope], Response],
    ) -> tuple[Response, bool]:
        """Execute fn once per idempotency_key.

        Returns (response, replayed_from_store).
        """
        if envelope.idempotency_key in self._idempotency:
            return self._idempotency[envelope.idempotency_key], True

        self.enqueue(envelope)
        self.mark_in_progress(envelope.span_id)
        resp = fn(envelope)
        if resp.status == "ok":
            self.mark_completed(envelope.span_id, resp)
        else:
            self.mark_blocked(envelope.span_id, resp.error or resp.status)
        return resp, False

    def in_progress_spans(self) -> list[SpanEntry]:
        return [e for e in self._spans.values() if e.status == "IN_PROGRESS"]
