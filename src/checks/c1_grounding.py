from pydantic import BaseModel

from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.clause import Clause, ClauseRegistry


class GroundingResult(BaseModel):
    grounded: bool
    clause_id: str | None = None
    char_offset: int | None = None
    reason: str


def _span_hits_non_groundable_fragment(
    clause: Clause,
    raw_start: int,
    raw_end: int,
) -> bool:
    """Return True if any fragment overlapping [raw_start, raw_end) is marked groundable=False."""
    if not clause.fragments:
        return False
    pos = 0
    matched_any = False
    for frag in clause.fragments:
        idx = clause.text.find(frag.text, pos) if frag.text else -1
        if idx == -1:
            continue
        f_start = idx
        f_end = idx + len(frag.text)
        pos = f_end
        if f_start < raw_end and f_end > raw_start:
            matched_any = True
            if not frag.groundable:
                return True
    if not matched_any:
        return any(not f.groundable for f in clause.fragments)
    return False


def ground(
    quote: str,
    registry: ClauseRegistry,
    *,
    audit_log: AuditLog | None = None,
    trace_id: str = "default",
    span_id: str | None = None,
    agent: str = "a1",
) -> GroundingResult:
    """C1 quote grounding: exact match via ClauseRegistry, enforcing fragment groundability."""
    spans: list[tuple[str, int, int]]
    if hasattr(registry, "find_quote_spans"):
        spans = registry.find_quote_spans(quote)
    else:
        spans = [(cid, off, off + len(quote)) for cid, off in registry.find_quote(quote)]

    res: GroundingResult | None = None
    rejected_for_groundability: str | None = None
    for clause_id, raw_start, raw_end in spans:
        clause = registry.get(clause_id)
        if clause is not None and _span_hits_non_groundable_fragment(clause, raw_start, raw_end):
            if rejected_for_groundability is None:
                rejected_for_groundability = clause_id
            continue
        res = GroundingResult(
            grounded=True,
            clause_id=clause_id,
            char_offset=raw_start,
            reason="exact_match",
        )
        break

    if res is None:
        if rejected_for_groundability is not None:
            res = GroundingResult(
                grounded=False,
                clause_id=rejected_for_groundability,
                char_offset=None,
                reason="fragment_not_groundable",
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
