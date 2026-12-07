from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from src.agents.a1_extractor import A1Extractor, ExtractedObligation
from src.agents.a2_verifier import A2BlindVerifier
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c1_grounding import GroundingResult, ground
from src.checks.c3_comparator import ComparisonResult, compare
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import SourceKind
from src.contracts.errors import AgentError
from src.contracts.obligation import Obligation
from src.orchestrator.broker import ContextBroker, PipelineState
from src.orchestrator.envelope import Envelope
from src.orchestrator.escalation import Escalation, EvidenceBundle, compute_sla_status
from src.orchestrator.queue import SpanQueue
from src.orchestrator.registry import (
    AgreedOn,
    VerificationRecord,
    VerifiedObligationRegistry,
)

C3_RETRY_CEILING = 2
DEFAULT_CLAUSE_BATCH_SIZE = 50


def iter_clause_batches(
    clauses: Sequence[Clause], batch_size: int = DEFAULT_CLAUSE_BATCH_SIZE
) -> list[list[Clause]]:
    """Deterministically batch clauses by document position, independent of agent output."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    if not clauses:
        return [[]]
    return [list(clauses[i : i + batch_size]) for i in range(0, len(clauses), batch_size)]


def build_pack_for_run(
    registry: ClauseRegistry,
    *,
    pack_builder: Callable[[ClauseRegistry, list[str]], ContextPack] | None = None,
    a1_result: Any = None,
) -> ContextPack:
    """Build the run's ContextPack from registry clauses alone, never from A1's output."""
    del a1_result  # Deliberately unused: A2's input must never depend on A1.
    builder = pack_builder or _default_pack_builder
    clause_ids = [c.clause_id for c in registry.clauses]
    return builder(registry, clause_ids)


def build_packs_for_run(
    registry: ClauseRegistry,
    *,
    pack_builder: Callable[[ClauseRegistry, list[str]], ContextPack] | None = None,
    batch_size: int = DEFAULT_CLAUSE_BATCH_SIZE,
) -> list[ContextPack]:
    """Build positional ContextPack batches matching A1's batch boundaries."""
    builder = pack_builder or _default_pack_builder
    return [
        builder(registry, [c.clause_id for c in batch])
        for batch in iter_clause_batches(registry.clauses, batch_size)
    ]


@dataclass
class QuoteRejection:
    obligation: ExtractedObligation
    grounding: GroundingResult
    agent: str
    reason: str


@dataclass
class MachineResult:
    trace_id: str
    verified_obligations: list[Obligation] = field(default_factory=list)
    rejected_quotes: list[tuple[ExtractedObligation, GroundingResult]] = field(default_factory=list)
    rejections: list[QuoteRejection] = field(default_factory=list)
    escalations: list[Escalation] = field(default_factory=list)
    retries_used: int = 0
    blocked_spans: list[str] = field(default_factory=list)
    verified_registry: VerifiedObligationRegistry = field(
        default_factory=VerifiedObligationRegistry
    )
    verification_records: dict[str, VerificationRecord] = field(default_factory=dict)

    @property
    def a2_rejected_count(self) -> int:
        return sum(1 for r in self.rejections if r.agent == "a2")

    @property
    def retry_count(self) -> int:
        return self.retries_used


def _default_pack_builder(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack:
    """Track B fallback pack builder when Track A's build_context_pack is not yet available."""
    id_set = set(clause_ids)
    targets = [c for c in registry.clauses if c.clause_id in id_set]
    return ContextPack(
        pack_id=f"CP-{registry.document_id.replace('/', '-')}-0001",
        document_id=registry.document_id,
        target_clauses=targets,
        neighbour_clauses=[],
        defined_terms={},
        document_meta={"document_id": registry.document_id},
    )


class PipelineMachine:
    """Deterministic Layer 3 maker-checker + escalation state machine."""

    def __init__(
        self,
        a1: A1Extractor,
        a2: A2BlindVerifier,
        *,
        audit_log: AuditLog | None = None,
        pack_builder: Callable[[ClauseRegistry, list[str]], ContextPack] | None = None,
        event_sink: Callable[[AuditEvent], None] | None = None,
        batch_size: int = DEFAULT_CLAUSE_BATCH_SIZE,
    ) -> None:
        self.a1 = a1
        self.a2 = a2
        self.audit_log = audit_log
        self.pack_builder = pack_builder or _default_pack_builder
        self.broker = ContextBroker()
        self.queue = SpanQueue()
        self._event_sink = event_sink
        self.batch_size = batch_size

    def _emit(
        self,
        trace_id: str,
        actor: str,
        action: str,
        outcome: str,
        payload: dict[str, Any] | None = None,
        span_id: str | None = None,
    ) -> None:
        ev = AuditEvent(
            trace_id=trace_id,
            span_id=span_id,
            actor=actor,
            action=action,
            outcome=outcome,
            payload=payload or {},
        )
        if self.audit_log is not None:
            self.audit_log.append(ev)
        if self._event_sink is not None:
            self._event_sink(ev)

    def _make_envelope(
        self,
        trace_id: str,
        to: str,
        role: str,
        scope: list[str],
        retry_index: int = 0,
    ) -> Envelope:
        span_id = f"{to}-{uuid4().hex[:8]}"
        return Envelope(
            trace_id=trace_id,
            span_id=span_id,
            **{"from": "orchestrator"},
            to=to,
            role=role,
            schema_name="obligation_extract/v1",
            context_scope=scope,
            payload={},
            constraints={"retry_index": retry_index},
            idempotency_key=f"{trace_id}:{to}:{retry_index}",
            created_at=datetime.now(UTC),
        )

    def run_layer3(
        self,
        registry: ClauseRegistry,
        record: DocumentRecord | None = None,
        *,
        trace_id: str | None = None,
    ) -> MachineResult:
        tid = trace_id or f"tr-{uuid4().hex[:8]}"
        res = MachineResult(trace_id=tid)
        state = PipelineState(trace_id=tid)

        # Build deterministic positional batches & ContextPacks BEFORE A1 runs
        batches = iter_clause_batches(registry.clauses, self.batch_size)
        packs = [self.pack_builder(registry, [c.clause_id for c in batch]) for batch in batches]
        for pack in packs:
            state.context_packs[pack.pack_id] = pack

        # 1. A1 extraction
        a1_env = self._make_envelope(tid, "a1", "extractor", ["clauses:raw"])
        self.queue.enqueue(a1_env)
        self.queue.mark_in_progress(a1_env.span_id)
        try:
            self.broker.assemble(a1_env.context_scope, registry, state, target_agent="a1")
            a1_obs: list[ExtractedObligation] = []
            for batch in batches:
                if batch:
                    a1_obs.extend(self.a1.run(batch))
            self._emit(tid, "A1", "extract", "ok", {"count": len(a1_obs)}, a1_env.span_id)
        except AgentError as exc:
            reason = f"A1 failed after retries/fallback: {exc.detail}"
            self.queue.mark_blocked(a1_env.span_id, reason)
            res.blocked_spans.append(a1_env.span_id)
            res.escalations.append(
                Escalation(
                    span_id=a1_env.span_id,
                    trace_id=tid,
                    kind="technical",
                    question="A1 extraction failed; retry document or inspect model endpoint.",
                    evidence=EvidenceBundle(check_failed="A1", reason=reason),
                    blocking=["layer3_extraction"],
                )
            )
            self._emit(tid, "A1", "extract", "BLOCKED", {"reason": reason}, a1_env.span_id)
            return res

        # 2. C1 exact quote grounding — NO RETRY on failure
        grounded: list[tuple[ExtractedObligation, GroundingResult]] = []
        for ob in a1_obs:
            g = ground(ob.quote, registry, audit_log=self.audit_log, trace_id=tid, agent="a1")
            if g.grounded:
                grounded.append((ob, g))
            else:
                res.rejected_quotes.append((ob, g))
                res.rejections.append(
                    QuoteRejection(obligation=ob, grounding=g, agent="a1", reason=g.reason)
                )

        # 3. A2 Blind Verifier + C3 Comparator loop (ceiling = 2 retries)
        grounded_obs = [ob for ob, _ in grounded]

        retry_history: list[str] = []
        a2_obs: list[ExtractedObligation] = []
        a2_grounded: list[tuple[ExtractedObligation, GroundingResult]] = []
        a2_grounded_obs: list[ExtractedObligation] = []
        cmp_res: ComparisonResult | None = None

        for attempt in range(C3_RETRY_CEILING + 1):
            a2_obs = []
            last_a2_span_id: str | None = None
            try:
                for batch_idx, pack in enumerate(packs):
                    if not pack.target_clauses:
                        continue
                    a2_env = self._make_envelope(
                        tid,
                        "a2",
                        "blind_verifier",
                        [f"context_pack:{pack.pack_id}"],
                        retry_index=attempt * max(len(packs), 1) + batch_idx,
                    )
                    last_a2_span_id = a2_env.span_id
                    self.queue.enqueue(a2_env)
                    self.queue.mark_in_progress(a2_env.span_id)
                    assembled = self.broker.assemble(
                        a2_env.context_scope, registry, state, target_agent="a2"
                    )
                    a2_obs.extend(self.a2.run(assembled["context_pack"]))
                self._emit(tid, "A2", "verify", "ok", {"count": len(a2_obs)}, last_a2_span_id)
            except AgentError as exc:
                reason = f"A2 failed after retries/fallback: {exc.detail}"
                if last_a2_span_id is not None:
                    self.queue.mark_blocked(last_a2_span_id, reason)
                    res.blocked_spans.append(last_a2_span_id)
                res.escalations.append(
                    Escalation(
                        span_id=last_a2_span_id or f"a2-{tid}",
                        trace_id=tid,
                        kind="technical",
                        question="A2 blind verification failed; retry or inspect model endpoint.",
                        evidence=EvidenceBundle(check_failed="A2", reason=reason),
                        blocking=["maker_checker"],
                    )
                )
                self._emit(tid, "A2", "verify", "BLOCKED", {"reason": reason}, last_a2_span_id)
                return res

            # C1 exact quote grounding on A2 output — NO RETRY on failure
            a2_grounded = []
            for ob in a2_obs:
                g = ground(ob.quote, registry, audit_log=self.audit_log, trace_id=tid, agent="a2")
                if g.grounded:
                    a2_grounded.append((ob, g))
                else:
                    res.rejected_quotes.append((ob, g))
                    res.rejections.append(
                        QuoteRejection(obligation=ob, grounding=g, agent="a2", reason=g.reason)
                    )
            a2_grounded_obs = [ob for ob, _ in a2_grounded]

            cmp_res = compare(grounded_obs, a2_grounded_obs)
            self._emit(
                tid,
                "C3",
                "compare",
                "agree" if cmp_res.agree else "disagree",
                {
                    "attempt": attempt,
                    "conflicts": len(cmp_res.field_conflicts),
                    "only_in_a1": cmp_res.only_in_a1,
                    "only_in_a2": cmp_res.only_in_a2,
                },
            )
            if cmp_res.agree:
                break

            summary = (
                f"attempt={attempt}: conflicts={len(cmp_res.field_conflicts)}, "
                f"only_a1={cmp_res.only_in_a1}, only_a2={cmp_res.only_in_a2}"
            )
            retry_history.append(summary)
            if attempt < C3_RETRY_CEILING:
                res.retries_used += 1
                a1_obs = []
                for batch in batches:
                    if batch:
                        a1_obs.extend(self.a1.run(batch, disagreement_hint=summary))
                grounded = []
                for ob in a1_obs:
                    g = ground(
                        ob.quote, registry, audit_log=self.audit_log, trace_id=tid, agent="a1"
                    )
                    if g.grounded:
                        grounded.append((ob, g))
                    else:
                        res.rejected_quotes.append((ob, g))
                        res.rejections.append(
                            QuoteRejection(obligation=ob, grounding=g, agent="a1", reason=g.reason)
                        )
                grounded_obs = [ob for ob, _ in grounded]

        if cmp_res is not None and not cmp_res.agree:
            first_ob = (
                grounded_obs[0] if grounded_obs else (a1_obs[0] if a1_obs else a2_grounded_obs[0])
            )
            clause: Clause | None = registry.get(first_ob.clause_id)
            frag = clause.fragments[0] if clause and clause.fragments else None
            res.escalations.append(
                Escalation(
                    span_id=a1_env.span_id,
                    trace_id=tid,
                    kind="disagreement",
                    question=(
                        "A1 and A2 disagreed after 2 retries; confirm the correct obligation."
                    ),
                    evidence=EvidenceBundle(
                        quote=first_ob.quote,
                        clause_id=first_ob.clause_id,
                        page=frag.page if frag else None,
                        bbox=frag.bbox if frag else None,
                        a1_answer=[o.model_dump(mode="json") for o in grounded_obs],
                        a2_answer=[o.model_dump(mode="json") for o in a2_grounded_obs],
                        retry_history=retry_history,
                        check_failed="C3",
                        reason="Maker-checker disagreement exceeded retry ceiling",
                        confidence=clause.min_confidence if clause else 1.0,
                        source=SourceKind.OCR.value if (clause and clause.has_ocr) else "NATIVE",
                    ),
                    blocking=["gate_1"],
                    deadline=first_ob.effective_date,
                    sla_status=compute_sla_status(first_ob.effective_date),
                )
            )
            return res

        # 4. Promote grounded + agreed obligations to VerifiedObligationRegistry
        agreed_map: dict[int, AgreedOn] = {
            0: "first_pass",
            1: "after_retry_1",
            2: "after_retry_2",
        }
        agreed_on: AgreedOn = agreed_map.get(res.retries_used, "after_retry_2")
        a1_groundings = [g for _, g in grounded]
        a2_groundings = [g for _, g in a2_grounded]
        is_scanned = record.is_scanned_doc if record else False
        for idx, (ob, g) in enumerate(grounded, start=1):
            clause = registry.get(g.clause_id or ob.clause_id)
            has_ocr = clause.has_ocr if clause else False
            min_conf = clause.min_confidence if clause else 1.0
            requires_human = has_ocr or is_scanned

            verified_ob = Obligation(
                obligation_id=f"{tid}::ob-{idx}",
                version=1,
                document_id=registry.document_id,
                clause_id=g.clause_id or ob.clause_id,
                quote=ob.quote,
                subject=ob.subject,
                action=ob.action,
                condition=ob.condition,
                threshold=ob.threshold,
                exceptions=ob.exceptions,
                effective_date=ob.effective_date,
                has_ocr=has_ocr,
                min_confidence=min_conf,
                is_scanned_doc=is_scanned,
                verified_by="human" if requires_human else "maker_checker",
                char_offset=g.char_offset,
            )
            ver = VerificationRecord(
                method="maker_checker",
                agreed_on=agreed_on,
                resolved_by="a1+a2",
                a1_grounding=a1_groundings,
                a2_grounding=a2_groundings,
            )
            res.verified_registry.register(verified_ob, ver)
            res.verification_records[verified_ob.obligation_id] = ver
            res.verified_obligations.append(verified_ob)

            if requires_human:
                frag = clause.fragments[0] if clause and clause.fragments else None
                res.escalations.append(
                    Escalation(
                        span_id=a1_env.span_id,
                        trace_id=tid,
                        kind="low_confidence",
                        question="OCR/scanned source cannot auto-pass; verify extracted values.",
                        evidence=EvidenceBundle(
                            quote=ob.quote,
                            clause_id=verified_ob.clause_id,
                            page=frag.page if frag else None,
                            bbox=frag.bbox if frag else None,
                            a1_answer=[ob.model_dump(mode="json")],
                            a2_answer=[o.model_dump(mode="json") for o in a2_grounded_obs],
                            check_failed="confidence_floor",
                            reason="OCR or scanned document source requires human verification",
                            confidence=min_conf,
                            source="OCR" if has_ocr else "NATIVE",
                        ),
                        blocking=["phase_4"],
                        deadline=ob.effective_date,
                        sla_status=compute_sla_status(ob.effective_date),
                    )
                )
        return res

    def resolve_disagreement(
        self,
        res: MachineResult,
        ob: Obligation,
        *,
        resolved_by: str,
        a1_grounding: list[GroundingResult] | None = None,
        a2_grounding: list[GroundingResult] | None = None,
    ) -> Obligation:
        """Record a human-resolved obligation into the VerifiedObligationRegistry."""
        human_ob = ob.model_copy(update={"verified_by": "human"})
        ver = VerificationRecord(
            method="maker_checker",
            agreed_on="human_resolved",
            resolved_by=resolved_by,
            a1_grounding=a1_grounding or [],
            a2_grounding=a2_grounding or [],
        )
        res.verified_registry.register(human_ob, ver)
        res.verification_records[human_ob.obligation_id] = ver
        res.verified_obligations.append(human_ob)
        self._emit(
            res.trace_id,
            "Human",
            "resolve_disagreement",
            "human_resolved",
            {"obligation_id": human_ob.obligation_id, "resolved_by": resolved_by},
        )
        return human_ob
