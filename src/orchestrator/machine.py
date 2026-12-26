from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from src.agents.a1_extractor import (
    A1Extractor,
    AllObligationsInvalidError,
    ExtractedObligation,
    QuarantinedObligation,
)
from src.agents.a2_verifier import A2BlindVerifier
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c1_grounding import GroundingResult, ground
from src.checks.c3_comparator import ComparisonResult, compare
from src.checks.c3_coverage import CoverageReport, evaluate_clause_coverage
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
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

# Kept at 0: 0/12 retries on NVIDIA (R3) and 0/6 retries on Typhoon (R1+R4 & R2).
C3_RETRY_CEILING = 0
# Clause batches read at once. Set by what the provider allows, not by this machine.
MAX_READERS = 4
DEFAULT_CLAUSE_BATCH_SIZE = 4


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
    builder = pack_builder or _resolve_default_pack_builder()
    clause_ids = [c.clause_id for c in registry.clauses]
    return builder(registry, clause_ids)


def _ensure_unique_pack_ids(packs: list[ContextPack]) -> list[ContextPack]:
    """Ensure multi-batch ContextPacks have distinct pack_ids so state keys never collide."""
    seen: set[str] = set()
    unique: list[ContextPack] = []
    for idx, pack in enumerate(packs, start=1):
        pid = pack.pack_id
        if pid in seen:
            base = pid[:-5] if pid.endswith("-0001") else pid
            pid = f"{base}-{idx:04d}"
            while pid in seen:
                pid = f"{pid}-{idx}"
            pack = pack.model_copy(update={"pack_id": pid})
        seen.add(pack.pack_id)
        unique.append(pack)
    return unique


def build_packs_for_run(
    registry: ClauseRegistry,
    *,
    pack_builder: Callable[[ClauseRegistry, list[str]], ContextPack] | None = None,
    batch_size: int = DEFAULT_CLAUSE_BATCH_SIZE,
) -> list[ContextPack]:
    """Build positional ContextPack batches matching A1's batch boundaries."""
    builder = pack_builder or _resolve_default_pack_builder()
    packs = [
        builder(registry, [c.clause_id for c in batch])
        for batch in iter_clause_batches(registry.clauses, batch_size)
    ]
    return _ensure_unique_pack_ids(packs)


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
    disputed_obligations: list[Obligation] = field(default_factory=list)
    rejected_quotes: list[tuple[ExtractedObligation, GroundingResult]] = field(default_factory=list)
    rejections: list[QuoteRejection] = field(default_factory=list)
    escalations: list[Escalation] = field(default_factory=list)
    retries_used: int = 0
    blocked_spans: list[str] = field(default_factory=list)
    verified_registry: VerifiedObligationRegistry = field(
        default_factory=VerifiedObligationRegistry
    )
    verification_records: dict[str, VerificationRecord] = field(default_factory=dict)
    coverage_report: CoverageReport | None = None
    coverage_escalations: list[Escalation] = field(default_factory=list)
    quarantined_obligations: list[QuarantinedObligation] = field(default_factory=list)
    context_packs: list[ContextPack] = field(default_factory=list)
    dispute_details: dict[str, dict[str, Any]] = field(default_factory=dict)
    disagreed_clauses: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def a2_rejected_count(self) -> int:
        return sum(1 for r in self.rejections if r.agent == "a2")

    @property
    def retry_count(self) -> int:
        return self.retries_used


def _default_pack_builder(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack:
    """Track B fallback/fixture pack builder kept intact for isolation & side-by-side testing."""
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


def _resolve_default_pack_builder() -> Callable[[ClauseRegistry, list[str]], ContextPack]:
    """Prefer Track A's build_context_pack seam; fall back cleanly to _default_pack_builder."""
    try:
        from src.docintel.api import build_context_pack

        return build_context_pack
    except ImportError:
        return _default_pack_builder


def _run_batch_calls(
    fn: Callable[[Any], list[ExtractedObligation]], items: list[Any]
) -> list[ExtractedObligation]:
    """Execute independent clause/pack batches concurrently (bounded) preserving order."""
    if not items:
        return []
    if len(items) == 1:
        return list(fn(items[0]))
    out: list[ExtractedObligation] = []
    with ThreadPoolExecutor(max_workers=min(MAX_READERS, len(items))) as pool:
        for batch_obs in pool.map(fn, items):
            out.extend(batch_obs)
    return out


def _run_batch_calls_with_quarantine(
    fn: Callable[[Any], list[ExtractedObligation]],
    items: list[Any],
    *,
    quarantine_owner: Any = None,
) -> tuple[list[ExtractedObligation], list[QuarantinedObligation]]:
    """Run batch calls, preserving partial valid obligations alongside per-item quarantines.

    Only halts (re-raises ``AllObligationsInvalidError``) when NO valid obligations
    survived across the batches while at least one batch had all items invalidated.
    Unparseable responses or endpoint errors (``AgentError``) always halt immediately.
    """
    if not items:
        return [], []
    if hasattr(quarantine_owner, "consume_quarantined"):
        quarantine_owner.consume_quarantined()

    halt_errors: list[AllObligationsInvalidError] = []

    def _call_one(item: Any) -> list[ExtractedObligation]:
        try:
            return list(fn(item))
        except AllObligationsInvalidError as exc:
            halt_errors.append(exc)
            return []

    out: list[ExtractedObligation] = []
    if len(items) == 1:
        out.extend(_call_one(items[0]))
    else:
        with ThreadPoolExecutor(max_workers=min(MAX_READERS, len(items))) as pool:
            for batch_obs in pool.map(_call_one, items):
                out.extend(batch_obs)

    quarantined: list[QuarantinedObligation] = []
    if hasattr(quarantine_owner, "consume_quarantined"):
        quarantined.extend(quarantine_owner.consume_quarantined())
    seen_q = {(q.agent, q.clause_id, str(q.raw_action), q.quote, q.error) for q in quarantined}
    for err in halt_errors:
        for q in err.quarantined:
            key = (q.agent, q.clause_id, str(q.raw_action), q.quote, q.error)
            if key not in seen_q:
                seen_q.add(key)
                quarantined.append(q)

    if not out and halt_errors:
        primary_err = halt_errors[0]
        raise AllObligationsInvalidError(
            primary_err.agent,
            primary_err.retry_index,
            primary_err.detail,
            quarantined=quarantined,
        ) from primary_err
    return out, quarantined


def _resolve_document_effective_date(
    registry: ClauseRegistry, record: DocumentRecord | None
) -> date | None:
    """Resolve document-level effective_date from DocumentRecord or commencement clauses."""
    if record is not None and record.effective_date is not None:
        return record.effective_date
    try:
        from src.docintel.api import extract_effective_date
    except ImportError:
        extract_effective_date = None
    for clause in registry.clauses:
        low = clause.text.lower()
        if not any(
            kw in low
            for kw in (
                "come into force",
                "shall come into effect",
                "with effect from",
                "effective from",
            )
        ):
            continue
        if extract_effective_date is not None:
            parsed, _, _ = extract_effective_date(clause.text)
            if parsed is not None:
                return parsed
    return None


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
        retry_ceiling: int = C3_RETRY_CEILING,
    ) -> None:
        self.a1 = a1
        self.a2 = a2
        self.audit_log = audit_log
        self.pack_builder = pack_builder or _resolve_default_pack_builder()
        self.broker = ContextBroker()
        self.queue = SpanQueue()
        self._event_sink = event_sink
        self.batch_size = batch_size
        self.retry_ceiling = max(0, retry_ceiling)

    def _record_quarantined(
        self,
        res: MachineResult,
        registry: ClauseRegistry,
        items: list[QuarantinedObligation],
        *,
        span_id: str,
        trace_id: str,
        blocking: list[str],
    ) -> None:
        existing = {
            (q.agent, q.clause_id, str(q.raw_action), q.quote) for q in res.quarantined_obligations
        }
        for q in items:
            key = (q.agent, q.clause_id, str(q.raw_action), q.quote)
            if key in existing:
                continue
            existing.add(key)
            res.quarantined_obligations.append(q)
            clause = registry.get(q.clause_id)
            frag = clause.fragments[0] if clause and clause.fragments else None
            verb_part = (
                f"rejected verb {q.raw_action!r}"
                if q.raw_action is not None
                else f"schema validation error ({q.error})"
            )
            self._emit(
                trace_id,
                q.agent.upper(),
                "quarantine_obligation",
                "quarantined",
                {
                    "clause_id": q.clause_id,
                    "raw_action": q.raw_action,
                    "quote": q.quote,
                    "error": q.error,
                },
                span_id,
            )
            res.escalations.append(
                Escalation(
                    span_id=span_id,
                    trace_id=trace_id,
                    kind="schema",
                    question=(
                        f"Quarantined {q.agent.upper()} obligation in clause {q.clause_id}: "
                        f"{verb_part}; verify and map manually."
                    ),
                    evidence=EvidenceBundle(
                        quote=q.quote,
                        clause_id=q.clause_id,
                        page=frag.page if frag else (clause.page_start if clause else None),
                        bbox=frag.bbox if frag else None,
                        a1_answer=[q.raw_item] if q.agent == "a1" else [],
                        a2_answer=[q.raw_item] if q.agent == "a2" else [],
                        check_failed="schema_action_enum",
                        reason=f"Quarantined out-of-enum/invalid item: {verb_part}",
                        confidence=clause.min_confidence if clause else 1.0,
                        source="OCR" if (clause and clause.has_ocr) else "NATIVE",
                    ),
                    blocking=blocking,
                )
            )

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

    def _finalize_coverage(
        self,
        res: MachineResult,
        registry: ClauseRegistry,
        tid: str,
        doc_effective_date: date | None,
    ) -> MachineResult:
        covered_obs = [*res.verified_obligations, *res.disputed_obligations]
        report, cov_escs = evaluate_clause_coverage(
            registry,
            covered_obs,
            trace_id=tid,
            deadline=doc_effective_date,
        )
        res.coverage_report = report
        res.coverage_escalations = cov_escs
        return res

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
        # Leaving the pool waits for A2, so no call is still going when the result is read.
        with ThreadPoolExecutor(max_workers=1) as pool:
            return self._run_layer3(registry, record, trace_id, pool)

    def _run_layer3(
        self,
        registry: ClauseRegistry,
        record: DocumentRecord | None,
        trace_id: str | None,
        pool: ThreadPoolExecutor,
    ) -> MachineResult:
        tid = trace_id or f"tr-{uuid4().hex[:8]}"
        res = MachineResult(trace_id=tid)
        state = PipelineState(trace_id=tid)
        doc_effective_date = _resolve_document_effective_date(registry, record)

        # Build deterministic positional batches & ContextPacks BEFORE A1 runs
        batches = iter_clause_batches(registry.clauses, self.batch_size)
        packs = _ensure_unique_pack_ids(
            [self.pack_builder(registry, [c.clause_id for c in batch]) for batch in batches]
        )
        for pack in packs:
            state.context_packs[pack.pack_id] = pack
        res.context_packs = list(packs)

        # 1. A1 extraction + A2 blind verifier (attempt 0) run concurrently.
        # A2 only receives pre-built context packs and never sees A1's output.
        # Audit events are still emitted strictly in deterministic order: A1 -> C1(a1) -> A2.
        a1_env = self._make_envelope(tid, "a1", "extractor", ["clauses:raw"])
        self.queue.enqueue(a1_env)
        self.queue.mark_in_progress(a1_env.span_id)
        non_empty_batches = [batch for batch in batches if batch]

        # Pre-assemble A2 attempt-0 packs before starting threads so Broker stays single-threaded.
        a2_initial_packs: list[ContextPack] = []
        a2_initial_last_span: str | None = None
        for batch_idx, pack in enumerate(packs):
            if not pack.target_clauses:
                continue
            a2_env0 = self._make_envelope(
                tid,
                "a2",
                "blind_verifier",
                [f"context_pack:{pack.pack_id}"],
                retry_index=batch_idx,
            )
            a2_initial_last_span = a2_env0.span_id
            self.queue.enqueue(a2_env0)
            self.queue.mark_in_progress(a2_env0.span_id)
            assembled0 = self.broker.assemble(
                a2_env0.context_scope, registry, state, target_agent="a2"
            )
            a2_initial_packs.append(assembled0["context_pack"])

        def _exec_a1() -> tuple[list[ExtractedObligation], list[QuarantinedObligation]]:
            return _run_batch_calls_with_quarantine(
                self.a1.run, non_empty_batches, quarantine_owner=self.a1
            )

        def _exec_a2_initial() -> tuple[list[ExtractedObligation], list[QuarantinedObligation]]:
            if not a2_initial_packs:
                return [], []
            return _run_batch_calls_with_quarantine(
                self.a2.run, a2_initial_packs, quarantine_owner=self.a2
            )

        a2_prefetched: tuple[list[ExtractedObligation], list[QuarantinedObligation]] | None = None
        a2_prefetched_exc: BaseException | None = None
        try:
            self.broker.assemble(a1_env.context_scope, registry, state, target_agent="a1")
            with ThreadPoolExecutor(max_workers=2) as l3_pool:
                fut_a1 = l3_pool.submit(_exec_a1)
                fut_a2 = l3_pool.submit(_exec_a2_initial)
                try:
                    a1_obs, a1_quarantined = fut_a1.result()
                except BaseException:
                    # Wait cleanly for A2 thread so no background calls linger.
                    try:
                        fut_a2.result()
                    except BaseException:
                        pass
                    raise
                try:
                    a2_prefetched = fut_a2.result()
                except BaseException as exc2:
                    a2_prefetched_exc = exc2
            self._record_quarantined(
                res,
                registry,
                a1_quarantined,
                span_id=a1_env.span_id,
                trace_id=tid,
                blocking=["gate_1"],
            )
            self._emit(
                tid,
                "A1",
                "extract",
                "ok",
                {"count": len(a1_obs), "quarantined": len(a1_quarantined)},
                a1_env.span_id,
            )
        except AllObligationsInvalidError as exc:
            self._record_quarantined(
                res,
                registry,
                exc.quarantined,
                span_id=a1_env.span_id,
                trace_id=tid,
                blocking=["layer3_extraction"],
            )
            reason = f"A1 failed: all obligations invalid ({exc.detail})"
            self.queue.mark_blocked(a1_env.span_id, reason)
            res.blocked_spans.append(a1_env.span_id)
            self._emit(tid, "A1", "extract", "BLOCKED", {"reason": reason}, a1_env.span_id)
            return self._finalize_coverage(res, registry, tid, doc_effective_date)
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
            return self._finalize_coverage(res, registry, tid, doc_effective_date)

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
                res.verified_registry.record_rejected(
                    clause_id=ob.clause_id,
                    action=ob.action,
                    quote=ob.quote,
                    agent="a1",
                    reason=g.reason,
                )

        # 3. A2 Blind Verifier + C3 Comparator loop (ceiling = 2 retries)
        grounded_obs = [ob for ob, _ in grounded]

        retry_history: list[str] = []
        a2_obs: list[ExtractedObligation] = []
        a2_grounded: list[tuple[ExtractedObligation, GroundingResult]] = []
        a2_grounded_obs: list[ExtractedObligation] = []
        cmp_res: ComparisonResult | None = None

        for attempt in range(self.retry_ceiling + 1):
            a2_obs = []
            last_a2_span_id: str | None = None
            try:
                if attempt == 0 and (a2_prefetched is not None or a2_prefetched_exc is not None):
                    last_a2_span_id = a2_initial_last_span
                    if a2_prefetched_exc is not None:
                        raise a2_prefetched_exc
                    assert a2_prefetched is not None
                    a2_obs, a2_quarantined = a2_prefetched
                else:
                    assembled_packs: list[ContextPack] = []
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
                        assembled_packs.append(assembled["context_pack"])
                    a2_obs, a2_quarantined = _run_batch_calls_with_quarantine(
                        self.a2.run, assembled_packs, quarantine_owner=self.a2
                    )

                self._record_quarantined(
                    res,
                    registry,
                    a2_quarantined,
                    span_id=last_a2_span_id or f"a2-{tid}",
                    trace_id=tid,
                    blocking=["gate_1"],
                )
                self._emit(
                    tid,
                    "A2",
                    "verify",
                    "ok",
                    {"count": len(a2_obs), "quarantined": len(a2_quarantined)},
                    last_a2_span_id,
                )
            except AllObligationsInvalidError as exc:
                self._record_quarantined(
                    res,
                    registry,
                    exc.quarantined,
                    span_id=last_a2_span_id or f"a2-{tid}",
                    trace_id=tid,
                    blocking=["maker_checker"],
                )
                reason = f"A2 failed: all obligations invalid ({exc.detail})"
                if last_a2_span_id is not None:
                    self.queue.mark_blocked(last_a2_span_id, reason)
                    res.blocked_spans.append(last_a2_span_id)
                self._emit(tid, "A2", "verify", "BLOCKED", {"reason": reason}, last_a2_span_id)
                return self._finalize_coverage(res, registry, tid, doc_effective_date)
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
                return self._finalize_coverage(res, registry, tid, doc_effective_date)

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
                    res.verified_registry.record_rejected(
                        clause_id=ob.clause_id,
                        action=ob.action,
                        quote=ob.quote,
                        agent="a2",
                        reason=g.reason,
                    )
            a2_grounded_obs = [ob for ob, _ in a2_grounded]

            import re as _re
            from datetime import datetime as _dt

            _doc_eff_date = None
            _ft = registry.full_text or ""
            _low = _ft.lower()
            _months = (
                r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
            )
            _date_re = rf"(?:{_months}\s+\d{{1,2}},\s*\d{{4}}|\d{{1,2}}\s+{_months}\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"
            for _pat in (
                rf"\bwith effect from\s+({_date_re})\b",
                rf"\bshall come into force on\s+({_date_re})\b",
                rf"\beffective\s+(?:from\s+|on\s+)?({_date_re})\b",
            ):
                _m = _re.search(_pat, _ft, flags=_re.IGNORECASE)
                if _m:
                    for _fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d"):
                        try:
                            _doc_eff_date = _dt.strptime(" ".join(_m.group(1).split()), _fmt).date()
                            break
                        except ValueError:
                            continue
                if _doc_eff_date is not None:
                    break
            if _doc_eff_date is None and ("immediate effect" in _low or "date of this circular" in _low):
                _m = _re.search(rf"\b({_date_re})\b", _ft)
                if _m:
                    for _fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d"):
                        try:
                            _doc_eff_date = _dt.strptime(" ".join(_m.group(1).split()), _fmt).date()
                            break
                        except ValueError:
                            continue

            cmp_res = compare(grounded_obs, a2_grounded_obs, doc_effective_date=_doc_eff_date)
            conflicted_here = {fc.a1_index for fc in cmp_res.field_conflicts}
            agreed_here = {i for i, _j in cmp_res.matched if i not in conflicted_here}
            self._emit(
                tid,
                "C3",
                "compare",
                "agree" if cmp_res.agree else "disagree",
                {
                    "attempt": attempt,
                    "a1_count": len(grounded_obs),
                    "a2_count": len(a2_grounded_obs),
                    "matched_count": len(cmp_res.matched),
                    "agreed_count": len(agreed_here),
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
            if attempt < self.retry_ceiling:
                res.retries_used += 1
                retry_env = self._make_envelope(
                    tid, "a1", "extractor", ["clauses:raw"], retry_index=attempt + 1
                )
                self.queue.enqueue(retry_env)
                self.queue.mark_in_progress(retry_env.span_id)
                try:
                    a1_obs, a1_retry_q = _run_batch_calls_with_quarantine(
                        lambda b, hint=summary: self.a1.run(
                            b, disagreement_hint=hint, use_cache=False
                        ),
                        non_empty_batches,
                        quarantine_owner=self.a1,
                    )
                    self._record_quarantined(
                        res,
                        registry,
                        a1_retry_q,
                        span_id=retry_env.span_id,
                        trace_id=tid,
                        blocking=["gate_1"],
                    )
                except AllObligationsInvalidError as exc:
                    self._record_quarantined(
                        res,
                        registry,
                        exc.quarantined,
                        span_id=retry_env.span_id,
                        trace_id=tid,
                        blocking=["maker_checker"],
                    )
                    reason = f"A1 retry failed: all obligations invalid ({exc.detail})"
                    retry_history.append(f"attempt={attempt} retry_failed: {exc.detail}")
                    self.queue.mark_blocked(retry_env.span_id, reason)
                    res.blocked_spans.append(retry_env.span_id)
                    self._emit(
                        tid,
                        "A1",
                        "extract_retry",
                        "BLOCKED",
                        {"reason": reason, "attempt": attempt},
                        retry_env.span_id,
                    )
                    break
                except AgentError as exc:
                    reason = f"A1 retry failed after retries/fallback: {exc.detail}"
                    retry_history.append(f"attempt={attempt} retry_failed: {exc.detail}")
                    self.queue.mark_blocked(retry_env.span_id, reason)
                    res.blocked_spans.append(retry_env.span_id)
                    res.escalations.append(
                        Escalation(
                            span_id=retry_env.span_id,
                            trace_id=tid,
                            kind="technical",
                            question=(
                                "A1 retry failed during maker-checker resolution; inspect endpoint."
                            ),
                            evidence=EvidenceBundle(
                                quote=grounded_obs[0].quote if grounded_obs else "",
                                clause_id=grounded_obs[0].clause_id if grounded_obs else None,
                                a1_answer=[o.model_dump(mode="json") for o in grounded_obs],
                                a2_answer=[o.model_dump(mode="json") for o in a2_grounded_obs],
                                retry_history=retry_history,
                                check_failed="A1",
                                reason=reason,
                            ),
                            blocking=["maker_checker"],
                        )
                    )
                    self._emit(
                        tid,
                        "A1",
                        "extract_retry",
                        "BLOCKED",
                        {"reason": reason, "attempt": attempt},
                        retry_env.span_id,
                    )
                    break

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
                        res.verified_registry.record_rejected(
                            clause_id=ob.clause_id,
                            action=ob.action,
                            quote=ob.quote,
                            agent="a1",
                            reason=g.reason,
                        )
                grounded_obs = [ob for ob, _ in grounded]

        # Record disputed obligations & escalate if C3 did not reach full agreement
        conflicted_a1 = {fc.a1_index for fc in cmp_res.field_conflicts} if cmp_res else set()
        agreed_a1_indices = (
            {i for i, _j in cmp_res.matched if i not in conflicted_a1}
            if cmp_res is not None
            else set()
        )
        if cmp_res is not None and not cmp_res.agree:
            for idx_a1 in cmp_res.only_in_a1:
                ob_u = grounded_obs[idx_a1]
                res.verified_registry.record_unresolved(
                    clause_id=ob_u.clause_id,
                    action=ob_u.action,
                    quote=ob_u.quote,
                    agent="a1",
                    reason="only_in_a1",
                )
            for idx_a2 in cmp_res.only_in_a2:
                ob_u = a2_grounded_obs[idx_a2]
                res.verified_registry.record_unresolved(
                    clause_id=ob_u.clause_id,
                    action=ob_u.action,
                    quote=ob_u.quote,
                    agent="a2",
                    reason="only_in_a2",
                )
            for fc in cmp_res.field_conflicts:
                ob_u = grounded_obs[fc.a1_index]
                res.verified_registry.record_unresolved(
                    clause_id=ob_u.clause_id,
                    action=ob_u.action,
                    quote=ob_u.quote,
                    agent="c3",
                    reason=f"field_conflict:{fc.field}",
                )

            if not any(
                e.kind == "technical" or (e.kind == "schema" and "layer3_extraction" in e.blocking)
                for e in res.escalations
            ):
                first_ob = (
                    grounded_obs[0]
                    if grounded_obs
                    else (a1_obs[0] if a1_obs else a2_grounded_obs[0])
                )
                clause_esc: Clause | None = registry.get(first_ob.clause_id)
                frag = clause_esc.fragments[0] if clause_esc and clause_esc.fragments else None
                retry_phrase = (
                    "on initial pass (retry ceiling 0)"
                    if res.retries_used == 0 and self.retry_ceiling == 0
                    else (
                        f"after {res.retries_used} "
                        f"{'retry' if res.retries_used == 1 else 'retries'}"
                    )
                )
                res.escalations.append(
                    Escalation(
                        span_id=a1_env.span_id,
                        trace_id=tid,
                        kind="disagreement",
                        question=(
                            f"A1 and A2 disagreed {retry_phrase}; confirm the correct obligation."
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
                            confidence=clause_esc.min_confidence if clause_esc else 1.0,
                            source=("OCR" if (clause_esc and clause_esc.has_ocr) else "NATIVE"),
                        ),
                        blocking=["gate_1"],
                        deadline=first_ob.effective_date or doc_effective_date,
                        sla_status=compute_sla_status(
                            first_ob.effective_date or doc_effective_date
                        ),
                    )
                )

        # 4. Promote independently verified obligations and preserve disputed ones for L4 debate
        agreed_map: dict[int, AgreedOn] = {
            0: "first_pass",
            1: "after_retry_1",
            2: "after_retry_2",
        }
        agreed_on: AgreedOn = agreed_map.get(res.retries_used, "after_retry_2")
        a1_groundings = [g for _, g in grounded]
        a2_groundings = [g for _, g in a2_grounded]
        matched_a2_by_a1 = dict(cmp_res.matched) if cmp_res is not None else {}
        is_scanned = record.is_scanned_doc if record else False
        promoted_idx = 0
        for a1_idx, (ob, g) in enumerate(grounded):
            if a1_idx not in agreed_a1_indices:
                continue
            promoted_idx += 1
            clause = registry.get(g.clause_id or ob.clause_id)
            has_ocr = clause.has_ocr if clause else False
            min_conf = clause.min_confidence if clause else 1.0
            clause_review = clause.needs_human_review if clause else False
            requires_human = has_ocr or is_scanned or clause_review
            a2_idx = matched_a2_by_a1.get(a1_idx)
            a2_model = a2_grounded_obs[a2_idx].model_used if a2_idx is not None else ""
            ob_eff_date = ob.effective_date or doc_effective_date

            verified_ob = Obligation(
                obligation_id=f"{tid}::ob-{promoted_idx}",
                version=1,
                document_id=registry.document_id,
                clause_id=g.clause_id or ob.clause_id,
                quote=ob.quote,
                subject=ob.subject,
                action=ob.action,
                condition=ob.condition,
                threshold=ob.threshold,
                exceptions=ob.exceptions,
                effective_date=ob_eff_date,
                has_ocr=has_ocr,
                min_confidence=min_conf,
                is_scanned_doc=is_scanned,
                requires_review=clause_review,
                verified_by="human" if requires_human else "maker_checker",
                char_offset=g.char_offset,
                model_used=ob.model_used,
            )
            ver = VerificationRecord(
                method="maker_checker",
                agreed_on=agreed_on,
                resolved_by="a1+a2",
                a1_model_used=ob.model_used,
                a2_model_used=a2_model,
                a1_grounding=a1_groundings,
                a2_grounding=a2_groundings,
            )
            res.verified_registry.register(verified_ob, ver)
            res.verification_records[verified_ob.obligation_id] = ver
            res.verified_obligations.append(verified_ob)

            if requires_human:
                frag = clause.fragments[0] if clause and clause.fragments else None
                review_reason = (
                    "Clause or fragment flagged for human review "
                    "(lexical_doubt/low_confidence/requires_review)"
                    if clause_review
                    else "OCR or scanned document source requires human verification"
                )
                res.escalations.append(
                    Escalation(
                        span_id=a1_env.span_id,
                        trace_id=tid,
                        kind="low_confidence",
                        question=(
                            "OCR/scanned or review-flagged source cannot auto-pass; "
                            "verify extracted values."
                        ),
                        evidence=EvidenceBundle(
                            quote=ob.quote,
                            clause_id=verified_ob.clause_id,
                            page=frag.page if frag else None,
                            bbox=frag.bbox if frag else None,
                            a1_answer=[ob.model_dump(mode="json")],
                            a2_answer=[o.model_dump(mode="json") for o in a2_grounded_obs],
                            check_failed="confidence_floor",
                            reason=review_reason,
                            confidence=min_conf,
                            source="OCR" if has_ocr else "NATIVE",
                        ),
                        blocking=["phase_4"],
                        deadline=ob_eff_date,
                        sla_status=compute_sla_status(ob_eff_date),
                    )
                )

        if cmp_res is not None and not cmp_res.agree:
            seen_disputed: set[tuple[str, str, str]] = set()
            disputed_idx = 0
            a1_by_clause: dict[str, list[dict[str, Any]]] = {}
            a2_by_clause: dict[str, list[dict[str, Any]]] = {}
            for ob_a1, g_a1 in grounded:
                c_key = g_a1.clause_id or ob_a1.clause_id
                a1_by_clause.setdefault(c_key, []).append(ob_a1.model_dump(mode="json"))
            for ob_a2, g_a2 in a2_grounded:
                c_key = g_a2.clause_id or ob_a2.clause_id
                a2_by_clause.setdefault(c_key, []).append(ob_a2.model_dump(mode="json"))

            # (ob, g, origin, a1_versions, a2_versions, field_conflicts)
            disputed_candidates: list[
                tuple[
                    ExtractedObligation,
                    GroundingResult,
                    str,
                    list[dict[str, Any]],
                    list[dict[str, Any]],
                    list[dict[str, Any]],
                ]
            ] = []
            for a1_idx in sorted(conflicted_a1):
                ob_c, g_c = grounded[a1_idx]
                a2_idx = matched_a2_by_a1.get(a1_idx)
                fconflicts = [
                    {
                        "field": fc.field,
                        "a1_value": str(fc.a1_value),
                        "a2_value": str(fc.a2_value),
                    }
                    for fc in cmp_res.field_conflicts
                    if fc.a1_index == a1_idx
                ]
                disputed_candidates.append(
                    (
                        ob_c,
                        g_c,
                        "field_conflict",
                        [ob_c.model_dump(mode="json")],
                        [a2_grounded[a2_idx][0].model_dump(mode="json")]
                        if a2_idx is not None
                        else [],
                        fconflicts,
                    )
                )
            for a1_idx in cmp_res.only_in_a1:
                ob_1, g_1 = grounded[a1_idx]
                cid_1 = g_1.clause_id or ob_1.clause_id
                disputed_candidates.append(
                    (
                        ob_1,
                        g_1,
                        "only_in_a1",
                        [ob_1.model_dump(mode="json")],
                        list(a2_by_clause.get(cid_1, [])),
                        [],
                    )
                )
            for a2_idx in cmp_res.only_in_a2:
                ob_2, g_2 = a2_grounded[a2_idx]
                cid_2 = g_2.clause_id or ob_2.clause_id
                disputed_candidates.append(
                    (
                        ob_2,
                        g_2,
                        "only_in_a2",
                        list(a1_by_clause.get(cid_2, [])),
                        [ob_2.model_dump(mode="json")],
                        [],
                    )
                )

            for d_ob, d_g, origin, a1_vers, a2_vers, fconflicts in disputed_candidates:
                cid_d = d_g.clause_id or d_ob.clause_id
                key = (cid_d, d_ob.action, d_ob.quote)
                if key in seen_disputed:
                    continue
                seen_disputed.add(key)
                disputed_idx += 1
                ob_id = f"{tid}::disputed-{disputed_idx}"
                clause = registry.get(cid_d)
                res.disputed_obligations.append(
                    Obligation(
                        obligation_id=ob_id,
                        version=1,
                        document_id=registry.document_id,
                        clause_id=cid_d,
                        quote=d_ob.quote,
                        subject=d_ob.subject,
                        action=d_ob.action,
                        condition=d_ob.condition,
                        threshold=d_ob.threshold,
                        exceptions=d_ob.exceptions,
                        effective_date=d_ob.effective_date or doc_effective_date,
                        has_ocr=clause.has_ocr if clause else False,
                        min_confidence=clause.min_confidence if clause else 1.0,
                        is_scanned_doc=is_scanned,
                        requires_review=True,
                        verified_by="human",
                        char_offset=d_g.char_offset,
                        model_used=d_ob.model_used,
                    )
                )
                res.dispute_details[ob_id] = {
                    "origin": origin,
                    "clause_id": cid_d,
                    "a1_versions": a1_vers,
                    "a2_versions": a2_vers,
                    "field_conflicts": fconflicts,
                    "retry_history": list(retry_history),
                }
                if cid_d not in res.disagreed_clauses:
                    res.disagreed_clauses[cid_d] = {
                        "clause_id": cid_d,
                        "a1_obligations": list(a1_by_clause.get(cid_d, [])),
                        "a2_obligations": list(a2_by_clause.get(cid_d, [])),
                        "retry_history": list(retry_history),
                    }

        escalated_clauses = {e.evidence.clause_id for e in res.escalations if e.evidence.clause_id}
        for clause in registry.clauses:
            if clause.needs_human_review and clause.clause_id not in escalated_clauses:
                frag = clause.fragments[0] if clause.fragments else None
                reasons_txt = "; ".join(clause.review_reasons) or (
                    "Clause flagged for human review (requires_review/lexical_doubt/non-groundable)"
                )
                res.escalations.append(
                    Escalation(
                        span_id=f"rev-{clause.clause_id}",
                        trace_id=tid,
                        kind="low_confidence",
                        question=(
                            "Clause carries Track A human-review markings; verify text and "
                            "provenance before compliance action."
                        ),
                        evidence=EvidenceBundle(
                            clause_id=clause.clause_id,
                            page=frag.page if frag else clause.page_start,
                            bbox=frag.bbox if frag else None,
                            check_failed="requires_review",
                            reason=reasons_txt,
                            confidence=clause.min_confidence,
                            source="OCR" if clause.has_ocr else "NATIVE",
                        ),
                        blocking=["gate_1"],
                    )
                )
        return self._finalize_coverage(res, registry, tid, doc_effective_date)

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
