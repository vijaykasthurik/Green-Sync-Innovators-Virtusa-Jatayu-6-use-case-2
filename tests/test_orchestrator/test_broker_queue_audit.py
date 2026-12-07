import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.orchestrator.broker import ContextBroker, PipelineState, ScopeViolation
from src.orchestrator.envelope import Envelope, Response
from src.orchestrator.queue import SpanQueue


def _sample_registry() -> ClauseRegistry:
    frag = TextFragment(
        text="Banks shall not levy pre-payment charges.",
        page=1,
        bbox=(72.0, 100.0, 480.0, 120.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        block_index=0,
    )
    clause = Clause(
        clause_id="RBI-2025-26-170::para-1::a",
        document_id="RBI/2025-26/170",
        heading_path=["1."],
        text=frag.text,
        fragments=[frag],
        char_start=0,
        char_end=len(frag.text),
        page_start=1,
        page_end=1,
    )
    return ClauseRegistry(document_id="RBI/2025-26/170", clauses=[clause], full_text=clause.text)


def test_envelope_validation_and_reexport() -> None:
    env = Envelope(
        trace_id="tr-1",
        span_id="sp-1",
        **{"from": "orchestrator"},
        to="a1",
        role="extractor",
        schema_name="obligation_extract/v1",
        context_scope=["clauses:raw"],
        payload={"doc": "rbi"},
        idempotency_key="idem-1",
        created_at=datetime.now(UTC),
    )
    assert env.to == "a1"
    with pytest.raises(ValidationError):
        Envelope(trace_id="tr-1", span_id="sp-2")  # missing required fields


def test_broker_enforces_a2_isolation_and_allowed_scopes() -> None:
    reg = _sample_registry()
    pack = ContextPack(
        pack_id="CP-rbi-0001",
        document_id=reg.document_id,
        target_clauses=reg.clauses,
        neighbour_clauses=[],
        defined_terms={},
        document_meta={"circular_no": "RBI/2025-26/170"},
    )
    state = PipelineState(
        trace_id="tr-1",
        spans={"a1-span-1": {"obligations": ["x"]}, "a3-span-1": {"arg": "yes"}},
        span_owners={"a1-span-1": "a1", "a3-span-1": "a3"},
        context_packs={"CP-rbi-0001": pack},
    )
    broker = ContextBroker()

    # A2 with an A1 span in scope MUST raise ScopeViolation
    with pytest.raises(ScopeViolation):
        broker.assemble(
            ["context_pack:CP-rbi-0001", "span:a1-span-1"],
            reg,
            state,
            target_agent="a2",
        )
    with pytest.raises(ScopeViolation):
        broker.assemble(["clauses:raw"], reg, state, target_agent="a2")

    # Allowed scopes
    a1_payload = broker.assemble(["clauses:raw"], reg, state, target_agent="a1")
    assert "clauses" in a1_payload

    a2_payload = broker.assemble(["context_pack:CP-rbi-0001"], reg, state, target_agent="a2")
    assert a2_payload["context_pack"].pack_id == "CP-rbi-0001"

    a4_payload = broker.assemble(["clauses:raw", "span:a3-span-1"], reg, state, target_agent="a4")
    assert "a3-span-1" in a4_payload["spans"]


def test_queue_idempotency_replays_without_reexecuting() -> None:
    q = SpanQueue()
    calls = 0

    def run_fn(env: Envelope) -> Response:
        nonlocal calls
        calls += 1
        return Response(envelope_id=env.span_id, status="ok", payload={"n": calls})

    env1 = Envelope(
        trace_id="tr-1",
        span_id="sp-1",
        **{"from": "orchestrator"},
        to="a1",
        role="extractor",
        schema_name="v1",
        context_scope=["clauses:raw"],
        payload={},
        idempotency_key="same-key",
        created_at=datetime.now(UTC),
    )
    env2 = env1.model_copy(update={"span_id": "sp-2"})

    r1, replayed1 = q.execute_idempotent(env1, run_fn)
    r2, replayed2 = q.execute_idempotent(env2, run_fn)

    assert replayed1 is False
    assert replayed2 is True
    assert calls == 1
    assert r1 == r2


def test_c6_audit_100_events_triggers_and_tamper_detection(tmp_path: Path) -> None:
    db_file = tmp_path / "audit.db"
    log = AuditLog(db_path=db_file)

    for i in range(100):
        log.append(
            AuditEvent(
                trace_id="tr-100",
                span_id=f"sp-{i}",
                actor="A1" if i % 2 == 0 else "C1",
                action="extract" if i % 2 == 0 else "ground",
                outcome="ok",
                payload={"index": i},
            )
        )

    assert log.verify_chain() is True

    # Append-only trigger blocks direct UPDATE and DELETE
    conn = sqlite3.connect(db_file)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("UPDATE audit_events SET outcome = 'tampered' WHERE seq = 50")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        conn.execute("DELETE FROM audit_events WHERE seq = 50")

    # Simulate privileged tampering (dropping trigger then modifying a row) -> verify_chain False
    conn.execute("DROP TRIGGER trg_audit_no_update")
    conn.execute("UPDATE audit_events SET outcome = 'tampered' WHERE seq = 50")
    conn.commit()
    conn.close()

    assert log.verify_chain() is False
    log.close()
