from pydantic import BaseModel

from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.clause import ClauseRegistry


class GroundingResult(BaseModel):
    grounded: bool
    clause_id: str | None = None
    char_offset: int | None = None
    reason: str


def ground(
    quote: str,
    registry: ClauseRegistry,
    *,
    audit_log: AuditLog | None = None,
    trace_id: str = "default",
    span_id: str | None = None,
    agent: str = "a1",
) -> GroundingResult:
    """C1 quote grounding: exact match via Susai's ClauseRegistry.find_quote(), zero retries."""
    hits = registry.find_quote(quote)
    if hits:
        clause_id, offset = hits[0]
        res = GroundingResult(
            grounded=True,
            clause_id=clause_id,
            char_offset=offset,
            reason="exact_match",
        )
    else:
        res = GroundingResult(
            grounded=False,
            clause_id=None,
            char_offset=None,
            reason="quote_not_present_in_source",
        )

    if audit_log is not None:
        audit_log.append(
            AuditEvent(
                trace_id=trace_id,
                span_id=span_id,
                actor="C1",
                action="quote_grounding",
                outcome="grounded" if res.grounded else "rejected",
                payload={
                    "agent": agent,
                    "grounded": res.grounded,
                    "clause_id": res.clause_id,
                    "char_offset": res.char_offset,
                    "reason": res.reason,
                    "quote": quote,
                },
            )
        )
    return res
