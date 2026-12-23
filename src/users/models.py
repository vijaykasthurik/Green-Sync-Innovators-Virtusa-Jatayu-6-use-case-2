"""Typed models for the five deterministic demo borrower accounts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DemoUser(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    name: str
    customer_id: str
    segment: str


class DecisionView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: str
    rule_id: str
    rule_version: int
    reason: str


class SourceView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    circular: str
    quote: str
    page: int | None = None


class DemoUserSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    name: str
    customer_id: str
    segment: str
    in_cohort: bool
    current_stage: int


class DemoUserState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    name: str
    customer_id: str
    segment: str
    in_cohort: bool
    current_stage: int
    decision: DecisionView | None = None
    source: SourceView | None = None
    reason: str | None = None
