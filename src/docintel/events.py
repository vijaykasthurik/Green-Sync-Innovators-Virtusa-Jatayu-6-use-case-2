from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

STAGE_ORDER: tuple[str, ...] = (
    "load",
    "measure",
    "route",
    "preprocess",
    "ocr",
    "merge",
    "strip_headers",
    "segment",
    "pack",
)

PipelineStage = Literal[
    "load",
    "measure",
    "route",
    "preprocess",
    "ocr",
    "merge",
    "strip_headers",
    "segment",
    "pack",
]

EventStatus = Literal["started", "completed", "skipped", "failed"]


@dataclass(frozen=True)
class PipelineEvent:
    """Progress event emitted by Track A stages for CLI and UI subscribers."""

    stage: str
    page: int | None
    status: str
    detail: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


EventCallback = Callable[[PipelineEvent], None]


def emit_event(
    callback: EventCallback | None,
    stage: str,
    status: str,
    detail: str = "",
    page: int | None = None,
) -> PipelineEvent:
    """Construct a PipelineEvent and deliver it to callback if provided."""
    event = PipelineEvent(
        stage=stage,
        page=page,
        status=status,
        detail=detail,
    )
    if callback is not None:
        callback(event)
    return event
