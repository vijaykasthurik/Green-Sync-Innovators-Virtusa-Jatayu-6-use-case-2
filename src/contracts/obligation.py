from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ThresholdSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float | int | str
    unit: str | None = None
    comparator: Literal["<", "<=", ">", ">=", "==", "!=", "max", "min", "exact"] = "=="


class Obligation(BaseModel):
    """Verified, versioned obligation produced by Track B (Track A never touches)."""

    model_config = ConfigDict(extra="forbid")

    obligation_id: str
    version: int = 1
    document_id: str
    clause_id: str
    quote: str
    subject: str
    action: Literal["require", "prohibit", "permit", "report", "disclose"]
    condition: str | None = None
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_date: date | None = None
    has_ocr: bool = False
    min_confidence: float = 1.0
    is_scanned_doc: bool = False
    requires_review: bool = False
    verified_by: Literal["maker_checker", "human"] = "maker_checker"
    char_offset: int | None = None
    model_used: str = ""
    satisfied_by_rule: str | None = None
