"""Typed models for issue reporting and admin actions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

IssueSeverity = Literal["low", "medium", "high", "critical"]
IssueStatus = Literal["open", "acknowledged", "held", "resolved", "rolled_back"]
IssueAction = Literal["acknowledge", "hold", "resolve", "roll_back"]

ACTION_TO_STATUS: dict[IssueAction, IssueStatus] = {
    "acknowledge": "acknowledged",
    "hold": "held",
    "resolve": "resolved",
    "roll_back": "rolled_back",
}


class IssueCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1)
    rule_id: str = Field(min_length=1)
    rule_version: int = Field(ge=1)
    stage: int = Field(ge=0, le=100)
    severity: IssueSeverity
    description: str = Field(min_length=1, max_length=2000)


class IssueActionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: IssueAction
    reason: str = Field(min_length=1, max_length=1000)


class Issue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    issue_id: str
    user_id: str
    rule_id: str
    rule_version: int
    stage: int
    severity: IssueSeverity
    description: str
    status: IssueStatus
    reported_at: str
    actioned_by: str | None = None
    actioned_at: str | None = None
    action_reason: str | None = None
    armed: bool = False


class IssueQueueOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    issues: list[Issue]
    armed: bool
    open_critical_count: int
