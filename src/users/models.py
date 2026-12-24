"""Typed models for the five deterministic demo borrower accounts."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class DemoUser(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    name: str
    customer_id: str
    segment: str


class DemoUserSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    name: str
    customer_id: str
    segment: str
    in_cohort: bool
    current_stage: int
