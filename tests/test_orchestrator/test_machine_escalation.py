import threading
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from src.agents.a1_extractor import ExtractedObligation
from src.audit.c6 import AuditLog
from src.contracts.clause import Clause
from src.contracts.context import ContextPack
from src.contracts.envelope import Envelope
from src.contracts.errors import AgentError
from src.contracts.obligation import ThresholdSpec
from src.orchestrator.escalation import compute_sla_status
from src.orchestrator.machine import PipelineMachine, build_pack_for_run
from src.orchestrator.queue import SpanQueue
from src.orchestrator.watchdog import Watchdog
from tests.fixtures import load_registry


class _AlwaysFailA1:
    def run(
        self,
        clauses: list[Clause],
        *,
        disagreement_hint: str | None = None,
        use_cache: bool | None = None,
    ):
        raise AgentError("a1", 1, "HTTP 500 from primary and fallback")


class _FixedA1:
    def __init__(self, threshold_val: int) -> None:
        self.threshold_val = threshold_val

    def run(
        self,
        clauses: list[Clause],
        *,
        disagreement_hint: str | None = None,
        use_cache: bool | None = None,
    ):
        return [
            ExtractedObligation(
                quote=clauses[0].text,
                clause_id=clauses[0].clause_id,
                subject="MSE floating rate term loans",
                action="prohibit",
                threshold=ThresholdSpec(value=self.threshold_val, unit="INR", comparator="<="),
            )
        ]


class _FixedA2:
    def __init__(self, threshold_val: int) -> None:
        self.threshold_val = threshold_val

    def run(self, pack: ContextPack):
        c = pack.target_clauses[0]
        return [
            ExtractedObligation(
                quote=c.text,
                clause_id=c.clause_id,
                subject="MSE floating rate term loans",
                action="prohibit",
                threshold=ThresholdSpec(value=self.threshold_val, unit="INR", comparator="<="),
            )
        ]


def test_always_500_stub_ends_blocked_with_readable_reason(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(_AlwaysFailA1(), _FixedA2(5000000), audit_log=audit)  # type: ignore[arg-type]

    res = machine.run_layer3(reg, trace_id="tr-fail")
    assert len(res.blocked_spans) == 1
    assert len(res.escalations) == 1
    assert res.escalations[0].kind == "technical"
    assert "HTTP 500" in res.escalations[0].evidence.reason
    assert audit.verify_chain() is True
    audit.close()


def test_forced_c3_disagreement_escalates_after_exact_two_retries(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(
        _FixedA1(2000000),  # type: ignore[arg-type]
        _FixedA2(2500000),  # type: ignore[arg-type]
        audit_log=audit,
        retry_ceiling=2,
    )

    res = machine.run_layer3(reg, trace_id="tr-disagree")
    assert res.retries_used == 2
    assert len(res.escalations) == 1
    esc = res.escalations[0]
    assert esc.kind == "disagreement"
    assert esc.evidence.quote == reg.clauses[0].text
    assert esc.evidence.page == 1
    assert esc.evidence.bbox == (72.0, 140.0, 520.0, 172.0)
    assert len(esc.evidence.a1_answer) == 1
    assert len(esc.evidence.a2_answer) == 1
    assert len(esc.evidence.retry_history) == 3  # attempt 0, 1, 2
    audit.close()


def test_watchdog_catches_frozen_in_progress_span(tmp_path: Path) -> None:
    audit = AuditLog(db_path=tmp_path / "audit.db")
    q = SpanQueue()
    env = Envelope(
        trace_id="tr-wd",
        span_id="sp-frozen",
        **{"from": "orchestrator"},
        to="a1",
        role="extractor",
        schema_name="v1",
        context_scope=["clauses:raw"],
        payload={},
        idempotency_key="k-frozen",
        created_at=datetime.now(UTC) - timedelta(minutes=20),
    )
    entry = q.enqueue(env)
    q.mark_in_progress("sp-frozen")
    entry.started_at = datetime.now(UTC) - timedelta(minutes=20)

    wd = Watchdog(timeout_seconds=300.0)
    blocked = wd.sweep(q, audit_log=audit)
    assert blocked == ["sp-frozen"]
    assert q.get("sp-frozen").status == "BLOCKED"
    assert audit.verify_chain() is True
    audit.close()


def test_sla_status_tiers() -> None:
    today = date(2026, 6, 1)
    assert compute_sla_status(date(2026, 6, 20), today) == "ok"
    assert compute_sla_status(date(2026, 6, 12), today) == "notify_owner"
    assert compute_sla_status(date(2026, 6, 6), today) == "escalate"
    assert compute_sla_status(date(2026, 6, 2), today) == "red"
    assert compute_sla_status(date(2026, 5, 30), today) == "exception_record"


class _FixedListA1:
    def __init__(self, obligations: list[ExtractedObligation]) -> None:
        self._obligations = obligations

    def run(
        self,
        clauses: list[Clause],
        *,
        disagreement_hint: str | None = None,
        use_cache: bool | None = None,
    ):
        return list(self._obligations)


class _FixedListA2:
    def __init__(self, obligations: list[ExtractedObligation]) -> None:
        self._obligations = obligations

    def run(self, pack: ContextPack):
        return list(self._obligations)


def test_c1_grounds_a2_output(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0 = reg.clauses[0]
    valid_ob = ExtractedObligation(
        quote=c0.text,
        clause_id=c0.clause_id,
        subject="MSE floating rate term loans",
        action="prohibit",
    )
    fabricated_ob = ExtractedObligation(
        quote="this sentence is not in the document",
        clause_id=c0.clause_id,
        subject="MSE floating rate term loans",
        action="prohibit",
    )
    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(
        _FixedListA1([valid_ob]),  # type: ignore[arg-type]
        _FixedListA2([valid_ob, fabricated_ob]),  # type: ignore[arg-type]
        audit_log=audit,
    )

    res = machine.run_layer3(reg, trace_id="tr-c1-a2")
    assert res.a2_rejected_count == 1
    a2_rejections = [r for r in res.rejections if r.agent == "a2"]
    assert len(a2_rejections) == 1
    assert a2_rejections[0].reason == "quote_not_present_in_source"

    events = audit.list_events("tr-c1-a2")
    a2_ground_rejections = [
        ev
        for ev in events
        if ev["actor"] == "C1"
        and ev["outcome"] == "rejected"
        and ev["payload"].get("agent") == "a2"
    ]
    assert len(a2_ground_rejections) == 1
    assert audit.verify_chain() is True
    audit.close()


def test_fabricated_a2_quote_does_not_escalate(tmp_path: Path) -> None:
    """A rejected A2 obligation must not reach C3 and must not cause a retry."""
    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0 = reg.clauses[0]
    valid_ob = ExtractedObligation(
        quote=c0.text,
        clause_id=c0.clause_id,
        subject="MSE floating rate term loans",
        action="prohibit",
    )
    fabricated_ob = ExtractedObligation(
        quote="this fabricated quote is absent from source",
        clause_id=c0.clause_id,
        subject="MSE floating rate term loans",
        action="require",
    )
    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(
        _FixedListA1([valid_ob]),  # type: ignore[arg-type]
        _FixedListA2([valid_ob, fabricated_ob]),  # type: ignore[arg-type]
        audit_log=audit,
    )

    res = machine.run_layer3(reg, trace_id="tr-c1-a2-no-esc")
    assert res.a2_rejected_count == 1
    assert res.retries_used == 0
    assert res.escalations == []
    assert len(res.verified_obligations) == 1
    assert audit.verify_chain() is True
    audit.close()


class _RecordingA2:
    last_pack_clause_ids: list[str] = []

    def run(self, pack: ContextPack):
        _RecordingA2.last_pack_clause_ids = [c.clause_id for c in pack.target_clauses]
        return []


def test_a2_sees_clauses_a1_ignored(tmp_path: Path) -> None:
    """A2's input must cover clauses A1 returned nothing for."""
    reg = load_registry("rbi_prepayment_charges_synthetic")
    c0 = reg.clauses[0]
    a1_only_c0 = [
        ExtractedObligation(
            quote=c0.text,
            clause_id=c0.clause_id,
            subject="MSE floating rate term loans",
            action="prohibit",
        )
    ]
    audit = AuditLog(db_path=tmp_path / "audit.db")
    _RecordingA2.last_pack_clause_ids = []
    machine = PipelineMachine(
        _FixedListA1(a1_only_c0),  # type: ignore[arg-type]
        _RecordingA2(),  # type: ignore[arg-type]
        audit_log=audit,
    )
    machine.run_layer3(reg, trace_id="tr-a2-all-clauses")
    seen = _RecordingA2.last_pack_clause_ids
    assert set(seen) == {c.clause_id for c in reg.clauses}
    assert len(seen) > len({ob.clause_id for ob in a1_only_c0})
    audit.close()


def test_pack_is_independent_of_a1() -> None:
    """The pack built for a run is byte-identical whatever A1 returns."""
    reg = load_registry("rbi_prepayment_charges_synthetic")
    some_obligation = ExtractedObligation(
        quote=reg.clauses[0].text,
        clause_id=reg.clauses[0].clause_id,
        subject="MSE floating rate term loans",
        action="prohibit",
    )
    p1 = build_pack_for_run(reg, a1_result=[])
    p2 = build_pack_for_run(reg, a1_result=[some_obligation])
    assert p1.model_dump_json() == p2.model_dump_json()


def test_verified_obligation_registry_human_resolution_and_versioning(tmp_path: Path) -> None:
    from src.checks.c1_grounding import ground
    from src.checks.c5_diff import DiffReport
    from src.contracts.obligation import Obligation
    from src.report.findings import Finding, submit_correction

    reg = load_registry("rbi_prepayment_charges_synthetic")
    audit = AuditLog(db_path=tmp_path / "audit.db")
    machine = PipelineMachine(
        _FixedA1(2000000),  # type: ignore[arg-type]
        _FixedA2(2500000),  # type: ignore[arg-type]
        audit_log=audit,
        retry_ceiling=2,
    )
    res = machine.run_layer3(reg, trace_id="tr-reg-human")
    assert len(res.escalations) == 1

    c0 = reg.clauses[0]
    g_a1 = ground(c0.text, reg, agent="a1")
    g_a2 = ground(c0.text, reg, agent="a2")
    resolved_ob = Obligation(
        obligation_id="tr-reg-human::ob-1",
        version=1,
        document_id=reg.document_id,
        clause_id=c0.clause_id,
        quote=c0.text,
        subject="MSE floating rate term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )
    human_ob = machine.resolve_disagreement(
        res,
        resolved_ob,
        resolved_by="compliance_officer_1",
        a1_grounding=[g_a1],
        a2_grounding=[g_a2],
    )
    entry_v1 = res.verified_registry.get(human_ob.obligation_id, version=1)
    assert entry_v1 is not None
    assert entry_v1.version == 1
    assert entry_v1.verification.method == "maker_checker"
    assert entry_v1.verification.agreed_on == "human_resolved"
    assert entry_v1.verification.resolved_by == "compliance_officer_1"
    assert entry_v1.verification.a1_grounding[0].grounded is True
    assert entry_v1.verification.a2_grounding[0].grounded is True

    finding = Finding(
        finding_id="F-001",
        obligation=human_ob,
        diff=DiffReport(),
        risk_score=80,
        is_drift=False,
        source_kind="NATIVE",
        min_confidence=1.0,
        verified_by="human",
    )
    v2_ob = submit_correction(
        finding,
        wrong_component="layer3_extraction",
        corrected_fields={"subject": "MSE floating rate term loans (corrected)"},
        actor="compliance_officer_2",
        audit_log=audit,
        trace_id="tr-reg-human",
        gold_path=tmp_path / "gold.jsonl",
        registry=res.verified_registry,
    )
    assert v2_ob.version == 2
    assert res.verified_registry.get(human_ob.obligation_id, version=1) is not None
    assert res.verified_registry.get(human_ob.obligation_id, version=2) is not None
    assert len(res.verified_registry.get_versions(human_ob.obligation_id)) == 2
    audit.close()


def test_the_blind_reader_starts_without_waiting_for_the_first(tmp_path: Path) -> None:
    second_started = threading.Event()

    class FirstWaits(_FixedA1):
        def run(self, clauses: list[Clause], *, disagreement_hint: str | None = None):
            assert second_started.wait(10), "the second reader waited for the first"
            return super().run(clauses, disagreement_hint=disagreement_hint)

    class SecondReports(_FixedA2):
        def run(self, pack: ContextPack):
            second_started.set()
            return super().run(pack)

    reg = load_registry("rbi_prepayment_charges_synthetic")
    with closing(AuditLog(db_path=tmp_path / "audit.db")) as audit:
        machine = PipelineMachine(FirstWaits(5000000), SecondReports(5000000), audit_log=audit)  # type: ignore[arg-type]
        res = machine.run_layer3(reg, trace_id="tr-together")
        assert not res.blocked_spans
        # What they found is still recorded first reader first.
        read = [e["actor"] for e in audit.list_events() if e["actor"] in ("A1", "A2")]
        assert read == sorted(read) and set(read) == {"A1", "A2"}
        assert audit.verify_chain()
