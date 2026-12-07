from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Usage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    cached: bool = False
    model: str = ""
    fallback_reason: str | None = None
    http_429_retries: int = 0


class Envelope(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    trace_id: str  # one circular, whole journey
    span_id: str
    parent_span: str | None = None
    from_: str = Field(alias="from")
    to: str
    role: str
    schema_name: str  # "obligation_extract/v1"
    context_scope: list[str]  # what this agent is ALLOWED to see
    payload: dict
    constraints: dict = Field(default_factory=dict)  # temperature, max_tokens, retry_index
    idempotency_key: str
    created_at: datetime


class Response(BaseModel):
    model_config = ConfigDict(extra="forbid")

    envelope_id: str
    status: Literal["ok", "schema_error", "agent_error", "timeout"]
    payload: dict | None = None
    usage: Usage | None = None
    error: str | None = None
