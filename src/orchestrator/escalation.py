from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

SLAStatus = Literal["ok", "notify_owner", "escalate", "red", "exception_record"]


class EvidenceBundle(BaseModel):
    quote: str = ""
    clause_id: str | None = None
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    a1_answer: list[dict[str, Any]] = Field(default_factory=list)
    a2_answer: list[dict[str, Any]] = Field(default_factory=list)
    retry_history: list[str] = Field(default_factory=list)
    check_failed: str = ""
    reason: str = ""
    confidence: float = 1.0
    source: Literal["NATIVE", "OCR"] = "NATIVE"


class Escalation(BaseModel):
    span_id: str
    trace_id: str
    kind: Literal[
        "technical",
        "schema",
        "disagreement",
        "unknown_data",
        "ambiguous",
        "low_confidence",
    ]
    question: str  # ONE sentence: what must the human decide
    evidence: EvidenceBundle
    blocking: list[str] = Field(default_factory=list)
    deadline: date | None = None
    sla_status: SLAStatus = "ok"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def compute_sla_status(deadline: date | None, today: date | None = None) -> SLAStatus:
    """Compute queue SLA tier from obligation effective_date."""
    if deadline is None:
        return "ok"
    ref = today or datetime.now(UTC).date()
    days_left = (deadline - ref).days
    if days_left < 0:
        return "exception_record"
    if days_left <= 2:
        return "red"
    if days_left <= 7:
        return "escalate"
    if days_left <= 14:
        return "notify_owner"
    return "ok"
