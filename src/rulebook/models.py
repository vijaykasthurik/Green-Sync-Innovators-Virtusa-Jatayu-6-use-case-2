"""Pydantic models for the Rulebook source and local Rulebook DB."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UpdateDecision = Literal["pending", "approved", "rejected"]


class RulebookEntry(BaseModel):
    entry_id: str
    rule_id: str
    revision: int = Field(ge=1)
    subject: str
    condition_field: str
    condition_op: str
    threshold_value: float
    threshold_unit: str
    action: str
    effective_from: str
    source_ref: str
    source_quote: str
    fetched_at: str


class RulebookUpdate(BaseModel):
    update_id: str
    entry_id: str
    rule_id: str
    from_revision: int | None = None
    to_revision: int = Field(ge=1)
    diff: str
    detected_at: str
    decision: UpdateDecision = "pending"
    decided_by: str | None = None
    decided_at: str | None = None
    decision_reason: str | None = None


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=1, max_length=1000)


class DraftVersionResult(BaseModel):
    rule_id: str
    version: int
    status: Literal["draft"] = "draft"
    source_ref: str
    source_quote: str
