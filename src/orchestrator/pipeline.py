"""Unified Track B end-to-end orchestrator (Layers 3 -> 4 -> 5 -> 6 + C6)."""

import hashlib
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator, DebateResult, run_debate, should_trigger_debate
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import load_model_configs
from src.agents.client import (
    FamilyGuard,
    build_independence_summary,
    build_maker_checker_deltas,
    summarize_key_telemetry,
)
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c2_double_read import double_read_threshold
from src.checks.c4_applicability import (
    Predicate,
    build_predicate,
    can_auto_pass,
    clause_on_failed_page,
    evaluate,
)
from src.checks.c5_diff import (
    DiffReport,
    NormalisedForm,
    RuleRecord,
    check_conflicts,
    diff_forms,
    obligation_to_normalised,
    resolve_rule_for_obligation,
    select_best_policy_hit,
)
from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.contracts.obligation import Obligation
from src.knowledge.index import HybridIndex
from src.knowledge.profile import BankProfile
from src.orchestrator.escalation import Escalation, EvidenceBundle, compute_sla_status
from src.orchestrator.machine import C3_RETRY_CEILING, PipelineMachine
from src.report.findings import assemble_findings
from src.report.risk import score as compute_risk_score
from src.report.store import (
    ExecutionMode,
    RunStore,
    TrackBRunResult,
    resolve_execution_mode,
    resolve_model_ids,
)


def compute_input_fingerprint(
    registry: ClauseRegistry,
    *,
    profile: BankProfile,
    policy_forms: dict[str, NormalisedForm] | None = None,
    rule_forms: dict[str, NormalisedForm] | None = None,
    predicates: dict[str, Predicate] | None = None,
    model_ids: dict[str, str] | None = None,
) -> str:
    """Compute a deterministic trace_id from canonical execution inputs."""
    canonical: dict[str, Any] = {
        "document_id": registry.document_id,
        "clauses": [(c.clause_id, c.text) for c in registry.clauses],
        "profile": {
            k: (v.value, v.version, v.as_of.isoformat()) for k, v in sorted(profile.fields.items())
        },
        "policy_forms": {
            k: v.model_dump(mode="json") for k, v in sorted((policy_forms or {}).items())
        },
        "rule_forms": {k: v.model_dump(mode="json") for k, v in sorted((rule_forms or {}).items())},
        "predicates": {k: v.model_dump(mode="json") for k, v in sorted((predicates or {}).items())},
        "model_ids": dict(sorted((model_ids or {}).items())),
    }
    digest = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"tr-{digest[:12]}"


def _is_annex_summary_clause(clause_id: str | None) -> bool:
    if not clause_id:
        return False
    tail = clause_id.split("::", 1)[-1].lower()
    return "annex" in tail and "summary" in tail


def _content_tokens(text: str) -> set[str]:
    import re

    stop = {
        "the",
        "and",
        "for",
        "with",
        "that",
        "from",
        "shall",
        "will",
        "not",
        "are",
        "any",
        "all",
        "per",
        "may",
        "into",
        "upon",
        "under",
        "within",
    }
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower()) if t not in stop}


def _norm_threshold_key(thr: Any) -> tuple[float, str] | None:
    if not thr:
        return None
    if isinstance(thr, dict):
        val, unit = thr.get("value"), thr.get("unit")
    else:
        val, unit = getattr(thr, "value", None), getattr(thr, "unit", None)
    if val is None:
        return None
    try:
        fval = round(float(val), 4)
    except (TypeError, ValueError):
        return None
    norm_u = str(unit or "").strip().lower().replace("_", " ")
    return (fval, norm_u)


MIN_TOKEN_ONLY_OVERLAP = 4


def filter_annex_summary_duplicates(
    obligations: list[Any],
    *,
    body_reference: list[Any] | None = None,
    min_token_only_overlap: int = MIN_TOKEN_ONLY_OVERLAP,
) -> tuple[list[Any], list[dict[str, str]]]:
    """Link annex summary-of-changes obligations to matching body clauses.

    Requires matching normalized threshold (if the annex row carries one) and positive
    token overlap; for token-only matches (no threshold), requires at least
    ``min_token_only_overlap`` shared content tokens (4, grounded in the 7 verified pairs:
    token overlaps [4, 5, 7, 5, 4, 5, 5], min=4, median=5). Any annex row below threshold
    or with an unmatched numeric requirement is kept as its own obligation.
    """
    body_pool = list(body_reference or []) + [
        ob for ob in obligations if not _is_annex_summary_clause(getattr(ob, "clause_id", None))
    ]
    if not body_pool:
        return list(obligations), []

    body_info = [
        (
            ob.obligation_id,
            ob.clause_id,
            _norm_threshold_key(getattr(ob, "threshold", None)),
            _content_tokens(f"{getattr(ob, 'subject', '')} {getattr(ob, 'quote', '')}"),
        )
        for ob in body_pool
    ]
    kept: list[Any] = []
    links: list[dict[str, str]] = []
    for ob in obligations:
        cid = getattr(ob, "clause_id", None)
        if not _is_annex_summary_clause(cid):
            kept.append(ob)
            continue
        o_thr = _norm_threshold_key(getattr(ob, "threshold", None))
        otoks = _content_tokens(f"{getattr(ob, 'subject', '')} {getattr(ob, 'quote', '')}")
        best_score = -1
        best_match: tuple[str, str] | None = None
        for boid, bcid, b_thr, btoks in body_info:
            # If the annex row specifies a numeric threshold, never link to a body row with a different one.
            if o_thr is not None and b_thr != o_thr:
                continue
            overlap = len(otoks & btoks)
            if o_thr is None and overlap < min_token_only_overlap:
                continue
            score = overlap + (10 if (o_thr is not None and b_thr == o_thr) else 0)
            if score > best_score:
                best_score = score
                best_match = (str(boid), str(bcid))
        if best_match is None:
            # Annex row carries a threshold/requirement not found in body — keep it!
            kept.append(ob)
            continue
        links.append(
            {
                "annex_obligation_id": str(getattr(ob, "obligation_id", "")),
                "annex_clause_id": str(cid),
                "linked_body_obligation_id": best_match[0],
                "linked_body_clause_id": best_match[1],
                "subject": str(getattr(ob, "subject", "")),
                "match_method": "threshold+tokens" if o_thr is not None else "tokens",
                "match_score": str(best_score),
            }
        )
    return kept, links


_MONTHS_RE = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
)
_DATE_BODY_RE = rf"(?:{_MONTHS_RE}\s+\d{{1,2}},\s*\d{{4}}|\d{{1,2}}\s+{_MONTHS_RE}\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"


def _parse_date_token(tok: str) -> Any:
    from datetime import datetime

    s = " ".join(tok.strip().split())
    for fmt in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def extract_circular_effective_date(full_text: str | None) -> Any:
    """Return datetime.date from explicit effective-date wording or immediate-effect header date."""
    if not full_text:
        return None
    for pat in (
        rf"\bwith effect from\s+({_DATE_BODY_RE})\b",
        rf"\bshall come into force on\s+({_DATE_BODY_RE})\b",
        rf"\beffective\s+(?:from\s+|on\s+)?({_DATE_BODY_RE})\b",
    ):
        m = re.search(pat, full_text, flags=re.IGNORECASE)
        if m:
            dt = _parse_date_token(m.group(1))
            if dt is not None:
                return dt
    low = full_text.lower()
    if "immediate effect" not in low and "date of this circular" not in low:
        return None
    m_hdr = re.search(rf"\b({_DATE_BODY_RE})\b", full_text)
    return _parse_date_token(m_hdr.group(1)) if m_hdr else None


def merge_annex_change_intents(
    finding_inputs: list[dict[str, Any]],
    *,
    body_obligation_id: str,
    annex_obligation_id: str,
    annex_intents: list[Any],
) -> list[dict[str, str]]:
    """Attach any annex-only change intent to its linked body obligation, marked 'from annex'.

    Skips annex action_differs intents whose required action contradicts the linked body
    obligation's own extracted action (prevents fake prohibit <-> require flips from summaries).
    """
    if not annex_intents:
        return []
    target = next(
        (
            fi
            for fi in finding_inputs
            if getattr(fi.get("obligation"), "obligation_id", None) == body_obligation_id
        ),
        None,
    )
    if target is None:
        return []
    body_action = getattr(target.get("obligation"), "action", None)
    existing = list(target.get("change_intents") or [])
    existing_types = {getattr(ci, "gap_type", None) for ci in existing}
    merged: list[dict[str, str]] = []
    for ci in annex_intents:
        gtype = getattr(ci, "gap_type", None)
        if gtype in existing_types:
            continue
        if getattr(ci, "direction", None) == "action_differs" and body_action:
            m_act = re.match(r"^action=([a-z_]+)", str(getattr(ci, "required_state", "")))
            if m_act and m_act.group(1) != str(body_action):
                continue
        reasons = list(getattr(ci, "review_reasons", None) or [])
        if "from annex" not in reasons:
            reasons.append("from annex")
        ev = list(getattr(ci, "evidence", None) or [])
        note = f"from annex ({annex_obligation_id})"
        if note not in ev:
            ev.append(note)
        attached = ci.model_copy(
            update={
                "obligation_id": body_obligation_id,
                "review_reasons": reasons,
                "evidence": ev,
            }
        )
        existing.append(attached)
        existing_types.add(gtype)
        merged.append(
            {
                "body_obligation_id": body_obligation_id,
                "annex_obligation_id": annex_obligation_id,
                "gap_type": str(gtype or ""),
                "origin": "from annex",
            }
        )
    if merged:
        target["change_intents"] = existing
    return merged


class TrackBOrchestrator:
    """Executes the full Track B pipeline from contract inputs to persisted Findings."""

    def __init__(
        self,
        *,
        a1: A1Extractor,
        a2: A2BlindVerifier,
        a3: A3Advocate,
        a4: A4Challenger,
        a5: A5Adjudicator,
        a6: A6GapAnalyst,
        audit_log: AuditLog,
        run_store: RunStore | None = None,
        pack_builder: Callable[[ClauseRegistry, list[str]], ContextPack] | None = None,
        retry_ceiling: int = C3_RETRY_CEILING,
    ) -> None:
        self.a1 = a1
        self.a2 = a2
        self.a3 = a3
        self.a4 = a4
        self.a5 = a5
        self.a6 = a6
        self.audit_log = audit_log
        for ag in (a3, a4, a5, a6):
            if hasattr(ag, "audit_log") and getattr(ag, "audit_log", None) is None:
                ag.audit_log = audit_log
        self.run_store = run_store
        self.machine = PipelineMachine(
            a1,
            a2,
            audit_log=audit_log,
            pack_builder=pack_builder,
            retry_ceiling=retry_ceiling,
        )

    def _run_layer5_core(
        self,
        ob: Obligation,
        *,
        clause: Any,
        record: DocumentRecord | None,
        pred: Predicate,
        app: Any,
        debate_res: DebateResult | None,
        policy_index: HybridIndex | None,
        policy_forms: dict[str, NormalisedForm],
        rule_forms: dict[str, NormalisedForm],
        rule_records: dict[str, RuleRecord] | None,
        active_obligations: list[Obligation] | None,
        tid: str,
        l3_disagreements: list[str] | None = None,
        l3_dispute_detail: dict[str, Any] | None = None,
        extra_review_reasons: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run shared Layer 5 policy retrieval, conflict check, rule resolution, C5 diff & A6."""
        l3_msgs = list(l3_disagreements or [])
        policy_cid = "unmatched-policy"
        if policy_index is not None:
            search_query = f"{ob.subject} {ob.condition or ''} {ob.quote}".strip()
            hits = policy_index.search(search_query, k=5, kind=DocType.POLICY)
            policy_cid = select_best_policy_hit(ob, hits, policy_forms=policy_forms)

        conflicts = check_conflicts(ob, active_obligations or [])
        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id=ob.obligation_id,
                actor="C5",
                action="conflict_detected" if conflicts else "conflict_check",
                outcome="CONFLICT" if conflicts else "CLEAR",
                payload={"conflicts": conflicts},
            )
        )
        base_meta: dict[str, Any] = {
            "obligation": ob,
            "predicate": pred,
            "applicability": app,
            "debate": debate_res,
            "requires_review": bool(
                ob.requires_review
                or not can_auto_pass(ob, record, applicability=app, clause=clause)
            ),
            "can_auto_pass": can_auto_pass(ob, record, applicability=app, clause=clause),
            "a5_ruling": debate_res.ruling if debate_res is not None else None,
            "a5_confidence": debate_res.confidence if debate_res is not None else None,
            "l3_dispute_detail": l3_dispute_detail,
        }
        if conflicts:
            return {
                **base_meta,
                "diff": DiffReport(
                    circular_vs_policy_status="skipped",
                    circular_vs_rule_status="skipped",
                    policy_vs_rule_status="skipped",
                ),
                "change_intents": [],
                "conflicts": conflicts,
                "regulatory_conflicts": conflicts,
                "l3_disagreements": l3_msgs,
                "gate_blocks": [],
                "rule_resolution": None,
            }

        circ_form = obligation_to_normalised(ob)
        pol_form = policy_forms.get(ob.clause_id) or policy_forms.get(policy_cid)
        rule_form, matched_rule, rule_res = resolve_rule_for_obligation(
            ob, policy_cid, rule_forms, rule_records
        )
        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id=ob.obligation_id,
                actor="C5",
                action="rule_resolution",
                outcome="MATCHED" if rule_res.matched else "UNMATCHED",
                payload=rule_res.model_dump(mode="json"),
            )
        )
        diff = diff_forms(circ_form, pol_form, rule_form)
        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id=ob.obligation_id,
                actor="C5",
                action="structural_diff",
                outcome="DRIFT" if diff.has_drift else "GAP",
                payload={
                    "circular_vs_policy": len(diff.circular_vs_policy),
                    "circular_vs_rule": len(diff.circular_vs_rule),
                    "policy_vs_rule": len(diff.policy_vs_rule),
                    "circular_vs_policy_status": diff.circular_vs_policy_status,
                    "circular_vs_rule_status": diff.circular_vs_rule_status,
                    "policy_vs_rule_status": diff.policy_vs_rule_status,
                },
            )
        )
        try:
            raw_intents = self.a6.run(
                ob.obligation_id,
                diff,
                policy_clause_id=policy_cid,
                rule_id=matched_rule.rule_id if matched_rule else f"RULE_{ob.action.upper()}",
                rule_version=f"v{matched_rule.version}" if matched_rule else "v3",
                conflicts=conflicts,
                trace_id=tid,
            )
        except TypeError:
            raw_intents = self.a6.run(
                ob.obligation_id,
                diff,
                policy_clause_id=policy_cid,
                rule_id=matched_rule.rule_id if matched_rule else f"RULE_{ob.action.upper()}",
                rule_version=f"v{matched_rule.version}" if matched_rule else "v3",
                conflicts=conflicts,
            )
        ob_risk = compute_risk_score(ob, diff, record)
        review_reasons: list[str] = list(extra_review_reasons or [])
        if ob.has_ocr:
            review_reasons.append("has_ocr")
        if ob.is_scanned_doc or (record is not None and record.is_scanned_doc):
            review_reasons.append("is_scanned_doc")
        if ob.requires_review or (clause is not None and clause.needs_human_review):
            review_reasons.append("requires_review")
        if ob.min_confidence < 0.85:
            review_reasons.append(f"low_confidence:{ob.min_confidence}")
        if app.value != "TRUE":
            review_reasons.append(f"applicability:{app.value}")
        needs_human = not can_auto_pass(ob, record, applicability=app, clause=clause)
        intents = [
            ci.model_copy(
                update={
                    "risk_score": ob_risk,
                    "human_review_required": needs_human,
                    "review_reasons": review_reasons,
                }
            )
            for ci in raw_intents
        ]
        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id=ob.obligation_id,
                actor="A6",
                action="explain_gaps",
                outcome="ok",
                payload={"intents": [ci.gap_type for ci in intents]},
            )
        )
        _not_cmp_policy = str(getattr(diff, "circular_vs_policy_status", "") or "").startswith(
            "not_compared"
        )
        if _not_cmp_policy:
            base_meta["requires_review"] = True
            base_meta["can_auto_pass"] = False
            if "not_compared_no_confident_match" not in review_reasons:
                review_reasons.append("not_compared_no_confident_match")
        return {
            **base_meta,
            "diff": diff,
            "change_intents": intents,
            "conflicts": [],
            "regulatory_conflicts": [],
            "l3_disagreements": l3_msgs,
            "gate_blocks": (
                ["Policy comparison not_compared: no confident match"] if _not_cmp_policy else []
            ),
            "rule_resolution": rule_res,
        }

    def run(
        self,
        registry: ClauseRegistry,
        *,
        record: DocumentRecord | None = None,
        profile: BankProfile,
        policy_index: HybridIndex | None = None,
        policy_forms: dict[str, NormalisedForm] | None = None,
        rule_forms: dict[str, NormalisedForm] | None = None,
        rule_records: dict[str, RuleRecord] | None = None,
        active_obligations: list[Obligation] | None = None,
        predicates: dict[str, Predicate] | None = None,
        mode: ExecutionMode = "offline_deterministic",
        model_ids: dict[str, str] | None = None,
        llm_records: list[dict] | None = None,
        pdf_path: str | Path | None = None,
        trace_id: str | None = None,
        high_impact_clauses: set[str] | None = None,
    ) -> TrackBRunResult:
        t0 = time.perf_counter()
        tid = trace_id or f"tr-{uuid4().hex[:8]}"

        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id="layer3-start",
                actor="Orchestrator",
                action="pipeline_started",
                outcome=mode,
                payload={"document_id": registry.document_id, "clauses": len(registry.clauses)},
            )
        )
        failed_pages = list(record.failed_pages) if record is not None else []
        extraction_incomplete = bool(failed_pages)
        failed_page_details: list[dict[str, Any]] = []
        if failed_pages and record is not None:
            for pno in failed_pages:
                prefix = f"page {pno} "
                reasons = [w for w in (record.warnings or []) if w.startswith(prefix)]
                failed_page_details.append({"page": pno, "reasons": reasons})
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id="extraction-incomplete",
                    actor="Orchestrator",
                    action="extraction_incomplete",
                    outcome="INCOMPLETE",
                    payload={"failed_pages": failed_pages, "details": failed_page_details},
                )
            )

        # Layer 3: A1 -> C1 -> ContextPack -> A2 -> C3 -> post-Layer-3 C3_coverage
        l3 = self.machine.run_layer3(registry, record=record, trace_id=tid)
        if l3.coverage_report is not None:
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id="layer3-coverage",
                    actor="C3_coverage",
                    action="coverage_check",
                    outcome=(
                        "GAP_FLAGGED"
                        if (
                            l3.coverage_report.clauses_with_language_no_obligation > 0
                            or l3.coverage_report.clauses_partial_coverage > 0
                        )
                        else "CLEAR"
                    ),
                    payload=l3.coverage_report.model_dump(mode="json"),
                )
            )
        all_l3_escalations = [*l3.escalations, *l3.coverage_escalations]
        rejected = [
            {"clause_id": ob.clause_id, "quote": ob.quote, "reason": g.reason}
            for ob, g in l3.rejected_quotes
        ]

        # Blocking technical/total-schema halts or 0 obligations halt downstream progression
        blocking_l3 = [
            e
            for e in l3.escalations
            if e.kind in ("technical", "disagreement")
            or (
                e.kind == "schema"
                and ("layer3_extraction" in e.blocking or "maker_checker" in e.blocking)
            )
        ]
        technical_l3 = [e for e in l3.escalations if e.kind == "technical"]
        fatal_schema_l3 = [
            e
            for e in l3.escalations
            if e.kind == "schema"
            and ("layer3_extraction" in e.blocking or "maker_checker" in e.blocking)
        ]
        clauses_meta = {
            c.clause_id: {
                "clause_id": c.clause_id,
                "heading_path": list(c.heading_path),
                "char_start": c.char_start,
                "char_end": c.char_end,
                "page_start": c.page_start,
                "page_end": c.page_end,
                "text": c.text,
                "min_confidence": c.min_confidence,
                "has_ocr": c.has_ocr,
                "requires_review": c.requires_review,
                "review_reasons": list(c.review_reasons),
                "fragments": [f.model_dump(mode="json") for f in c.fragments],
            }
            for c in registry.clauses
        }
        packs_dump = [p.model_dump(mode="json") for p in l3.context_packs]
        quar_dump = [q.model_dump(mode="json") for q in l3.quarantined_obligations]

        def _resolved_meta() -> tuple[ExecutionMode, dict[str, str]]:
            cfgs = load_model_configs()
            eff_mode: ExecutionMode = mode
            if mode.startswith("live_") and llm_records:
                eff_mode = resolve_execution_mode(llm_records, cfgs, offline=False)
            eff_models = dict(model_ids or {})
            if llm_records:
                dyn = resolve_model_ids(llm_records, cfgs)
                for s, m in dyn.items():
                    if any(r.get("slot") == s and r.get("model") for r in llm_records):
                        eff_models[s] = m
                    elif s not in eff_models:
                        eff_models[s] = m
            return eff_mode, eff_models

        if (
            technical_l3
            or fatal_schema_l3
            or (not l3.verified_obligations and not l3.disputed_obligations)
        ):
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id="layer3-blocked",
                    actor="Orchestrator",
                    action="pipeline_halted",
                    outcome="BLOCKED",
                    payload={"escalations": [e.kind for e in blocking_l3]},
                )
            )
            eff_mode, eff_models = _resolved_meta()
            res = TrackBRunResult(
                trace_id=tid,
                mode=eff_mode,
                document_record=record,
                model_ids=eff_models,
                llm_records=llm_records or [],
                verified_obligations=l3.verified_obligations,
                rejected_quotes=rejected,
                c3_agree=False if blocking_l3 else True,
                c3_summary="Halted at Layer 3 due to blocking escalation or 0 grounded quotes",
                escalations=all_l3_escalations,
                coverage_report=l3.coverage_report,
                context_packs=packs_dump,
                clauses=clauses_meta,
                registry_full_text=registry.full_text,
                disagreed_clauses=l3.disagreed_clauses,
                dispute_details=l3.dispute_details,
                quarantined_obligations=quar_dump,
                extraction_incomplete=extraction_incomplete,
                failed_page_details=failed_page_details,
                blocked=True,
                findings=[],
                pdf_path=str(pdf_path) if pdf_path else None,
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                audit_verified=self.audit_log.verify_chain(),
            )
            if self.run_store is not None:
                self.run_store.save(res)
            return res

        # Layer 4 & Layer 5 per verified obligation
        escalations = list(all_l3_escalations)
        debates: dict[str, DebateResult] = {}
        finding_inputs: list[dict] = []
        policy_forms = policy_forms or {}
        rule_forms = rule_forms or {}
        predicates = predicates or {}
        high_impact = high_impact_clauses or set()

        verified_entries = l3.verified_registry.all_latest()
        for reg_entry in verified_entries:
            ob = reg_entry.obligation
            clause = registry.get(ob.clause_id)

            # C2 numeric threshold double-read check before downstream drafting
            c2 = double_read_threshold(ob)
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=ob.obligation_id,
                    actor="C2",
                    action="number_double_read",
                    outcome="agree" if c2.agreed else "disagree",
                    payload={
                        "status": c2.status,
                        "extracted": list(c2.extracted_normalised)
                        if c2.extracted_normalised
                        else None,
                        "candidates": [
                            c.model_dump(mode="json") for c in c2.independent_candidates
                        ],
                        "reason": c2.reason,
                    },
                )
            )
            if not c2.agreed:
                ob = ob.model_copy(update={"requires_review": True})
                escalations.append(
                    Escalation(
                        span_id=ob.obligation_id,
                        trace_id=tid,
                        kind="disagreement",
                        question=(
                            "C2 threshold double-read disagreed with extracted value; "
                            "confirm threshold."
                        ),
                        evidence=EvidenceBundle(
                            quote=ob.quote,
                            clause_id=ob.clause_id,
                            check_failed="C2",
                            reason=c2.reason,
                            confidence=ob.min_confidence,
                            source="OCR" if ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=ob.effective_date,
                        sla_status=compute_sla_status(ob.effective_date),
                    )
                )

            pred = predicates.get(ob.clause_id) or build_predicate(
                ob, profile, document_context=registry.full_text
            )
            app = evaluate(pred, profile)
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=ob.obligation_id,
                    actor="C4",
                    action="applicability_eval",
                    outcome=app.value,
                    payload={
                        "predicate": pred.expression,
                        "evaluated_with": app.evaluated_with,
                        "missing_fields": app.missing_fields,
                    },
                )
            )

            # Enforce OCR/scanned, review flags, and C4 applicability gate in code
            if not can_auto_pass(ob, record, applicability=app, clause=clause):
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=ob.obligation_id,
                        actor="Gate",
                        action="confidence_floor_enforced",
                        outcome="human_required",
                        payload={
                            "has_ocr": ob.has_ocr,
                            "min_confidence": ob.min_confidence,
                            "requires_review": ob.requires_review,
                            "applicability": app.value,
                        },
                    )
                )

            # Conditional A3 -> A4 -> A5 debate runs BEFORE UNKNOWN missing-field escalation
            debate_res: DebateResult | None = None
            is_hi = ob.clause_id in high_impact
            trigger_flags = {
                "UNKNOWN": app.value == "UNKNOWN",
                "is_high_impact": is_hi,
                "len(exceptions)>=2": len(ob.exceptions) >= 2,
                "has_l3_disagreement": False,
            }
            triggered = should_trigger_debate(ob, app.value, is_high_impact=is_hi)
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=ob.obligation_id,
                    actor="Layer4",
                    action="debate_trigger_eval",
                    outcome="triggered" if triggered else "skipped",
                    payload={
                        "triggers_evaluated": list(trigger_flags.keys()),
                        "results": trigger_flags,
                    },
                )
            )
            if triggered:
                debate_res = run_debate(
                    ob,
                    registry,
                    app.evaluated_with,
                    self.a3,
                    self.a4,
                    self.a5,
                    trace_id=tid,
                )
                debates[ob.obligation_id] = debate_res
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=ob.obligation_id,
                        actor="A5",
                        action="debate_ruling_recommendation",
                        outcome=debate_res.ruling,
                        payload={
                            "reasoning": debate_res.reasoning,
                            "advocate_model": debate_res.advocate_model,
                            "challenger_model": debate_res.challenger_model,
                            "adjudicator_model": debate_res.adjudicator_model,
                        },
                    )
                )

            # Missing profile data -> UNKNOWN escalation; do NOT proceed to draft/auto-pass
            if app.value == "UNKNOWN" and app.missing_fields:
                escalations.append(
                    Escalation(
                        span_id=ob.obligation_id,
                        trace_id=tid,
                        kind="unknown_data",
                        question=(
                            f"Supply missing bank profile field(s): "
                            f"{', '.join(app.missing_fields)}."
                        ),
                        evidence=EvidenceBundle(
                            quote=ob.quote,
                            clause_id=ob.clause_id,
                            check_failed="C4",
                            reason=app.reason,
                            confidence=ob.min_confidence,
                            source="OCR" if ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=ob.effective_date,
                        sla_status=compute_sla_status(ob.effective_date),
                    )
                )
                continue

            # FALSE applicability routes to Compliance sign-off & Findings (no ChangeIntent)
            if app.value == "FALSE":
                finding_inputs.append(
                    {
                        "obligation": ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                    }
                )
                continue

            # Stage 5 rule: clauses intersecting failed_pages must never produce ChangeIntents
            touched_failed = clause_on_failed_page(clause, record)
            if touched_failed:
                frag = clause.fragments[0] if clause and clause.fragments else None
                escalations.append(
                    Escalation(
                        span_id=ob.obligation_id,
                        trace_id=tid,
                        kind="low_confidence",
                        question=(
                            f"Source page(s) {touched_failed} failed OCR/extraction; "
                            "verify document page before drafting ChangeIntents."
                        ),
                        evidence=EvidenceBundle(
                            quote=ob.quote,
                            clause_id=ob.clause_id,
                            page=touched_failed[0],
                            bbox=frag.bbox if frag else None,
                            check_failed="failed_pages",
                            reason=f"Clause overlaps DocumentRecord.failed_pages={touched_failed}",
                            confidence=ob.min_confidence,
                            source="OCR" if ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=ob.effective_date,
                        sla_status=compute_sla_status(ob.effective_date),
                    )
                )
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=ob.obligation_id,
                        actor="Gate",
                        action="failed_pages_gate",
                        outcome="blocked_change_intent",
                        payload={"failed_pages": touched_failed, "clause_id": ob.clause_id},
                    )
                )
                finding_inputs.append(
                    {
                        "obligation": ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "conflicts": [f"Blocked: clause touches failed_pages={touched_failed}"],
                        "regulatory_conflicts": [],
                        "l3_disagreements": [],
                        "gate_blocks": [f"Blocked: clause touches failed_pages={touched_failed}"],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                    }
                )
                continue

            finding_inputs.append(
                self._run_layer5_core(
                    ob,
                    clause=clause,
                    record=record,
                    pred=pred,
                    app=app,
                    debate_res=debate_res,
                    policy_index=policy_index,
                    policy_forms=policy_forms,
                    rule_forms=rule_forms,
                    rule_records=rule_records,
                    active_obligations=active_obligations,
                    tid=tid,
                )
            )

        # Fix B: Route unresolved L3 disagreements through A3 -> A4 -> A5 debate,
        # admitting `ruling == "applies"` to Layer 5 while closing `does_not_apply`
        # and keeping `cannot_determine` out of Layer 5 with explicit escalation.
        # Dedup BOTH verified and disputed annex summary obligations against ALL body obligations
        # (prevents verified annex rows like ob-6/ob-7/ob-8 from escaping deduplication).
        _all_l3_obs = [re.obligation for re in verified_entries] + list(l3.disputed_obligations)
        _all_body_obs = [
            ob for ob in _all_l3_obs if not _is_annex_summary_clause(getattr(ob, "clause_id", None))
        ]
        _kept_all, annex_links = filter_annex_summary_duplicates(
            _all_l3_obs, body_reference=_all_body_obs
        )
        _linked_annex_ids = {lnk["annex_obligation_id"] for lnk in annex_links}
        # Remove any verified annex rows that were linked to a body obligation from finding_inputs.
        finding_inputs = [
            fi
            for fi in finding_inputs
            if getattr(fi.get("obligation"), "obligation_id", None) not in _linked_annex_ids
        ]
        filtered_disputed = [
            ob for ob in l3.disputed_obligations if ob.obligation_id not in _linked_annex_ids
        ]
        for link in annex_links:
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=link["annex_obligation_id"],
                    actor="Layer4",
                    action="annex_summary_deduplicated",
                    outcome="linked_to_body",
                    payload=link,
                )
            )
        _annex_ob_by_id = {ob.obligation_id: ob for ob in _all_l3_obs}
        linked_annex_pairs = [
            (_annex_ob_by_id[lnk["annex_obligation_id"]], lnk["linked_body_obligation_id"])
            for lnk in annex_links
            if lnk["annex_obligation_id"] in _annex_ob_by_id
        ]
        # Debates across independent disputed obligations run concurrently (max 4 workers);
        # audit events and findings are still appended strictly in deterministic original order.
        disputed_prep: list[tuple[Any, Any, dict[str, Any], Any, Any]] = []
        for raw_d_ob in filtered_disputed:
            d_ob = raw_d_ob.model_copy(update={"requires_review": True})
            clause = registry.get(d_ob.clause_id)
            dispute_detail = dict(l3.dispute_details.get(d_ob.obligation_id) or {})
            pred = predicates.get(d_ob.clause_id) or build_predicate(
                d_ob, profile, document_context=registry.full_text
            )
            app = evaluate(pred, profile)
            disputed_prep.append((d_ob, clause, dispute_detail, pred, app))

        debate_results: dict[str, DebateResult] = {}
        if len(disputed_prep) == 1:
            d_ob0, _c0, _dd0, _p0, app0 = disputed_prep[0]
            debate_results[d_ob0.obligation_id] = run_debate(
                d_ob0,
                registry,
                app0.evaluated_with,
                self.a3,
                self.a4,
                self.a5,
                trace_id=tid,
            )
        elif disputed_prep:
            from concurrent.futures import ThreadPoolExecutor

            def _run_one_debate(
                item: tuple[Any, Any, dict[str, Any], Any, Any],
            ) -> tuple[str, DebateResult]:
                d_ob_i, _c_i, _dd_i, _p_i, app_i = item
                res_i = run_debate(
                    d_ob_i,
                    registry,
                    app_i.evaluated_with,
                    self.a3,
                    self.a4,
                    self.a5,
                    trace_id=tid,
                )
                return d_ob_i.obligation_id, res_i

            with ThreadPoolExecutor(max_workers=min(4, len(disputed_prep))) as deb_pool:
                for ob_id_res, deb_res in deb_pool.map(_run_one_debate, disputed_prep):
                    debate_results[ob_id_res] = deb_res

        for d_ob, clause, dispute_detail, pred, app in disputed_prep:
            l3_msg = "Layer 3 A1 vs A2 disagreement exceeded retry ceiling"
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=d_ob.obligation_id,
                    actor="C4",
                    action="applicability_eval",
                    outcome=app.value,
                    payload={
                        "predicate": pred.expression,
                        "evaluated_with": app.evaluated_with,
                        "missing_fields": app.missing_fields,
                    },
                )
            )
            if not can_auto_pass(d_ob, record, applicability=app, clause=clause):
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=d_ob.obligation_id,
                        actor="Gate",
                        action="confidence_floor_enforced",
                        outcome="human_required",
                        payload={
                            "has_ocr": d_ob.has_ocr,
                            "min_confidence": d_ob.min_confidence,
                            "requires_review": d_ob.requires_review,
                            "applicability": app.value,
                        },
                    )
                )
            is_hi = d_ob.clause_id in high_impact
            trigger_flags = {
                "UNKNOWN": app.value == "UNKNOWN",
                "is_high_impact": is_hi,
                "len(exceptions)>=2": len(d_ob.exceptions) >= 2,
                "has_l3_disagreement": True,
            }
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=d_ob.obligation_id,
                    actor="Layer4",
                    action="debate_trigger_eval",
                    outcome="triggered",
                    payload={
                        "triggers_evaluated": list(trigger_flags.keys()),
                        "results": trigger_flags,
                    },
                )
            )
            debate_res = debate_results[d_ob.obligation_id]
            debates[d_ob.obligation_id] = debate_res
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=d_ob.obligation_id,
                    actor="A5",
                    action="debate_ruling_recommendation",
                    outcome=debate_res.ruling,
                    payload={
                        "reasoning": debate_res.reasoning,
                        "confidence": debate_res.confidence,
                        "advocate_model": debate_res.advocate_model,
                        "challenger_model": debate_res.challenger_model,
                        "adjudicator_model": debate_res.adjudicator_model,
                    },
                )
            )
            dispute_detail["a5_ruling"] = debate_res.ruling
            dispute_detail["a5_confidence"] = debate_res.confidence

            if debate_res.ruling == "does_not_apply":
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=d_ob.obligation_id,
                        actor="Layer4",
                        action="disputed_obligation_closed",
                        outcome="does_not_apply",
                        payload={
                            "clause_id": d_ob.clause_id,
                            "confidence": debate_res.confidence,
                        },
                    )
                )
                finding_inputs.append(
                    {
                        "obligation": d_ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "conflicts": [],
                        "regulatory_conflicts": [],
                        "l3_disagreements": [l3_msg],
                        "gate_blocks": ["Closed at Layer 4: A5 ruled does_not_apply"],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                        "rule_resolution": None,
                        "requires_review": True,
                        "can_auto_pass": False,
                        "a5_ruling": debate_res.ruling,
                        "a5_confidence": debate_res.confidence,
                        "l3_dispute_detail": dispute_detail,
                    }
                )
                continue

            if debate_res.ruling != "applies":
                frag = clause.fragments[0] if clause and clause.fragments else None
                escalations.append(
                    Escalation(
                        span_id=d_ob.obligation_id,
                        trace_id=tid,
                        kind="ambiguous",
                        question=(
                            f"A5 adjudicator could not determine disputed obligation in clause "
                            f"{d_ob.clause_id}; confirm applicability and correct extraction."
                        ),
                        evidence=EvidenceBundle(
                            quote=d_ob.quote,
                            clause_id=d_ob.clause_id,
                            page=frag.page if frag else (clause.page_start if clause else None),
                            bbox=frag.bbox if frag else None,
                            a1_answer=dispute_detail.get("a1_versions", []),
                            a2_answer=dispute_detail.get("a2_versions", []),
                            retry_history=dispute_detail.get("retry_history", []),
                            check_failed="A5",
                            reason=(
                                f"A5 ruling={debate_res.ruling} "
                                f"(confidence={debate_res.confidence}); excluded from Layer 5"
                            ),
                            confidence=d_ob.min_confidence,
                            source="OCR" if d_ob.has_ocr else "NATIVE",
                        ),
                        blocking=["gate_1", "layer5_gap_analysis"],
                        deadline=d_ob.effective_date,
                        sla_status=compute_sla_status(d_ob.effective_date),
                    )
                )
                finding_inputs.append(
                    {
                        "obligation": d_ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "conflicts": [l3_msg],
                        "regulatory_conflicts": [],
                        "l3_disagreements": [l3_msg],
                        "gate_blocks": [f"Excluded from Layer 5: A5 ruled {debate_res.ruling}"],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                        "rule_resolution": None,
                        "requires_review": True,
                        "can_auto_pass": False,
                        "a5_ruling": debate_res.ruling,
                        "a5_confidence": debate_res.confidence,
                        "l3_dispute_detail": dispute_detail,
                    }
                )
                continue

            # debate_res.ruling == "applies" -> eligible for Layer 5 with review gate locked
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=d_ob.obligation_id,
                    actor="Layer4",
                    action="disputed_obligation_admitted_l5",
                    outcome="applies",
                    payload={
                        "clause_id": d_ob.clause_id,
                        "confidence": debate_res.confidence,
                        "requires_review": True,
                    },
                )
            )
            c2 = double_read_threshold(d_ob)
            self.audit_log.append(
                AuditEvent(
                    trace_id=tid,
                    span_id=d_ob.obligation_id,
                    actor="C2",
                    action="number_double_read",
                    outcome="agree" if c2.agreed else "disagree",
                    payload={
                        "status": c2.status,
                        "extracted": list(c2.extracted_normalised)
                        if c2.extracted_normalised
                        else None,
                        "candidates": [
                            c.model_dump(mode="json") for c in c2.independent_candidates
                        ],
                        "reason": c2.reason,
                    },
                )
            )
            if not c2.agreed:
                escalations.append(
                    Escalation(
                        span_id=d_ob.obligation_id,
                        trace_id=tid,
                        kind="disagreement",
                        question=(
                            "C2 threshold double-read disagreed with extracted value; "
                            "confirm threshold."
                        ),
                        evidence=EvidenceBundle(
                            quote=d_ob.quote,
                            clause_id=d_ob.clause_id,
                            check_failed="C2",
                            reason=c2.reason,
                            confidence=d_ob.min_confidence,
                            source="OCR" if d_ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=d_ob.effective_date,
                        sla_status=compute_sla_status(d_ob.effective_date),
                    )
                )

            if app.value == "UNKNOWN" and app.missing_fields:
                escalations.append(
                    Escalation(
                        span_id=d_ob.obligation_id,
                        trace_id=tid,
                        kind="unknown_data",
                        question=(
                            f"Supply missing bank profile field(s): "
                            f"{', '.join(app.missing_fields)}."
                        ),
                        evidence=EvidenceBundle(
                            quote=d_ob.quote,
                            clause_id=d_ob.clause_id,
                            check_failed="C4",
                            reason=app.reason,
                            confidence=d_ob.min_confidence,
                            source="OCR" if d_ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=d_ob.effective_date,
                        sla_status=compute_sla_status(d_ob.effective_date),
                    )
                )
                continue

            if app.value == "FALSE":
                finding_inputs.append(
                    {
                        "obligation": d_ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "conflicts": [],
                        "regulatory_conflicts": [],
                        "l3_disagreements": [l3_msg],
                        "gate_blocks": [],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                        "rule_resolution": None,
                        "requires_review": True,
                        "can_auto_pass": False,
                        "a5_ruling": debate_res.ruling,
                        "a5_confidence": debate_res.confidence,
                        "l3_dispute_detail": dispute_detail,
                    }
                )
                continue

            touched_failed = clause_on_failed_page(clause, record)
            if touched_failed:
                frag = clause.fragments[0] if clause and clause.fragments else None
                escalations.append(
                    Escalation(
                        span_id=d_ob.obligation_id,
                        trace_id=tid,
                        kind="low_confidence",
                        question=(
                            f"Source page(s) {touched_failed} failed OCR/extraction; "
                            "verify document page before drafting ChangeIntents."
                        ),
                        evidence=EvidenceBundle(
                            quote=d_ob.quote,
                            clause_id=d_ob.clause_id,
                            page=touched_failed[0],
                            bbox=frag.bbox if frag else None,
                            check_failed="failed_pages",
                            reason=f"Clause overlaps DocumentRecord.failed_pages={touched_failed}",
                            confidence=d_ob.min_confidence,
                            source="OCR" if d_ob.has_ocr else "NATIVE",
                        ),
                        blocking=["layer5_gap_analysis"],
                        deadline=d_ob.effective_date,
                        sla_status=compute_sla_status(d_ob.effective_date),
                    )
                )
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=d_ob.obligation_id,
                        actor="Gate",
                        action="failed_pages_gate",
                        outcome="blocked_change_intent",
                        payload={"failed_pages": touched_failed, "clause_id": d_ob.clause_id},
                    )
                )
                finding_inputs.append(
                    {
                        "obligation": d_ob,
                        "diff": DiffReport(
                            circular_vs_policy_status="skipped",
                            circular_vs_rule_status="skipped",
                            policy_vs_rule_status="skipped",
                        ),
                        "change_intents": [],
                        "conflicts": [f"Blocked: clause touches failed_pages={touched_failed}"],
                        "regulatory_conflicts": [],
                        "l3_disagreements": [l3_msg],
                        "gate_blocks": [f"Blocked: clause touches failed_pages={touched_failed}"],
                        "predicate": pred,
                        "applicability": app,
                        "debate": debate_res,
                        "rule_resolution": None,
                        "requires_review": True,
                        "can_auto_pass": False,
                        "a5_ruling": debate_res.ruling,
                        "a5_confidence": debate_res.confidence,
                        "l3_dispute_detail": dispute_detail,
                    }
                )
                continue

            finding_inputs.append(
                self._run_layer5_core(
                    d_ob,
                    clause=clause,
                    record=record,
                    pred=pred,
                    app=app,
                    debate_res=debate_res,
                    policy_index=policy_index,
                    policy_forms=policy_forms,
                    rule_forms=rule_forms,
                    rule_records=rule_records,
                    active_obligations=active_obligations,
                    tid=tid,
                    l3_disagreements=[l3_msg],
                    l3_dispute_detail=dispute_detail,
                    extra_review_reasons=["l3_disputed_a5_applies"],
                )
            )

        # Never lose a change intent when linking an annex summary row to a body obligation:
        # run deterministic Layer 5 diff/intent check on each linked annex row and attach any
        # gap_type the body obligation does not already carry, marked "from annex".
        # Linked annex rows INHERIT the body obligation's matched policy section and rule:
        # no separate policy_index.search() for linked annex rows. If the body obligation is
        # not_compared/skipped, the annex row produces NO intent on its own (prevents tiny
        # summary cells like "Release documents / 30 days" matching unrelated policy clauses).
        _body_fi_by_id = {
            getattr(fi.get("obligation"), "obligation_id", None): fi for fi in finding_inputs
        }
        for a_ob, body_ob_id in linked_annex_pairs:
            body_fi = _body_fi_by_id.get(body_ob_id)
            if body_fi is None:
                continue
            body_diff = body_fi.get("diff")
            body_cvp = str(getattr(body_diff, "circular_vs_policy_status", "") or "")
            if not body_cvp or body_cvp.startswith("not_compared") or body_cvp == "skipped":
                continue
            a_clause = registry.get(a_ob.clause_id)
            a_pred = predicates.get(a_ob.clause_id) or build_predicate(
                a_ob, profile, document_context=registry.full_text
            )
            a_app = evaluate(a_pred, profile)
            a_res = self._run_layer5_core(
                a_ob,
                clause=a_clause,
                record=record,
                pred=a_pred,
                app=a_app,
                debate_res=None,
                policy_index=None,  # inherit body's match — never run a separate search!
                policy_forms=policy_forms,
                rule_forms=rule_forms,
                rule_records=rule_records,
                active_obligations=active_obligations,
                tid=tid,
                extra_review_reasons=["from annex"],
            )
            merged_cis = merge_annex_change_intents(
                finding_inputs,
                body_obligation_id=body_ob_id,
                annex_obligation_id=a_ob.obligation_id,
                annex_intents=a_res.get("change_intents") or [],
            )
            for m in merged_cis:
                self.audit_log.append(
                    AuditEvent(
                        trace_id=tid,
                        span_id=body_ob_id,
                        actor="Layer5",
                        action="annex_change_intent_merged",
                        outcome="attached_to_body",
                        payload=m,
                    )
                )

        # Drop same-clause generic-actor duplicate extractions (e.g. subject='banks' duplicating
        # a specific-subject obligation with the exact same normalized threshold in the same clause).
        _GENERIC_ACTORS = frozenset(
            {"bank", "banks", "scb", "scbs", "lender", "lenders", "institution", "institutions"}
        )
        _specific_keys = {
            (
                str(getattr(fi.get("obligation"), "clause_id", "")),
                _norm_threshold_key(getattr(fi.get("obligation"), "threshold", None)),
            )
            for fi in finding_inputs
            if _norm_threshold_key(getattr(fi.get("obligation"), "threshold", None)) is not None
            and str(getattr(fi.get("obligation"), "subject", "")).strip().lower()
            not in _GENERIC_ACTORS
        }
        finding_inputs = [
            fi
            for fi in finding_inputs
            if not (
                str(getattr(fi.get("obligation"), "subject", "")).strip().lower() in _GENERIC_ACTORS
                and (
                    str(getattr(fi.get("obligation"), "clause_id", "")),
                    _norm_threshold_key(getattr(fi.get("obligation"), "threshold", None)),
                )
                in _specific_keys
            )
        ]

        _circ_eff_date = extract_circular_effective_date(registry.full_text)
        if _circ_eff_date:
            for fi in finding_inputs:
                _ob = fi.get("obligation")
                if _ob is not None and not getattr(_ob, "effective_date", None):
                    _new_ob = _ob.model_copy(update={"effective_date": _circ_eff_date})
                    fi["obligation"] = _new_ob
                    _diff = fi.get("diff")
                    if _diff is not None and fi.get("change_intents"):
                        _new_risk = compute_risk_score(_new_ob, _diff, record)
                        fi["change_intents"] = [
                            ci.model_copy(update={"risk_score": _new_risk})
                            for ci in fi["change_intents"]
                        ]

        findings = assemble_findings(finding_inputs, registry, record=record)
        self.audit_log.append(
            AuditEvent(
                trace_id=tid,
                span_id="layer6-findings",
                actor="Layer6",
                action="assemble_findings",
                outcome="ok",
                payload={"count": len(findings)},
            )
        )

        # Compute separated conflict counters, per-key telemetry, and honest independence notes
        per_key_tel, http_429_by_key, _ = summarize_key_telemetry(llm_records or [])
        guard = getattr(getattr(self.a1, "client", None), "_family_guard", None)
        if not isinstance(guard, FamilyGuard):
            guard = None
        indep = build_independence_summary(
            llm_records or [],
            load_model_configs(),
            family_guard=guard,
        )
        mc_deltas = build_maker_checker_deltas(
            verified_count=len(l3.verified_obligations),
            disputed_count=len(l3.disputed_obligations),
            a1_a2_same_family=bool(indep.get("a1_a2_same_family")),
        )
        reg_conflicts_n = sum(len(f.regulatory_conflicts) for f in findings)
        l3_disagrees_n = sum(len(f.l3_disagreements) for f in findings)
        gate_blocks_n = sum(len(f.gate_blocks) for f in findings)

        eff_mode, eff_models = _resolved_meta()
        res = TrackBRunResult(
            trace_id=tid,
            mode=eff_mode,
            document_record=record,
            model_ids=eff_models,
            llm_records=llm_records or [],
            verified_obligations=l3.verified_obligations,
            rejected_quotes=rejected,
            c3_agree=False if blocking_l3 else True,
            c3_summary=(
                f"A1 and A2 agreed ({l3.retries_used} C3 retries)"
                if not blocking_l3
                else (
                    f"Partial verification: {len(l3.verified_obligations)} agreed, "
                    f"{len(blocking_l3)} escalated"
                )
            ),
            debates=debates,
            escalations=escalations,
            coverage_report=l3.coverage_report,
            conflicts_found=reg_conflicts_n,
            l3_disagreements_count=l3_disagrees_n,
            gate_blocks_count=gate_blocks_n,
            disputed_count=len(l3.disputed_obligations),
            per_key_telemetry=per_key_tel,
            http_429_by_key=http_429_by_key,
            independence_status={
                "a1_a2_same_family": indep.get("a1_a2_same_family"),
                "a3_a4_same_family": indep.get("a3_a4_same_family"),
                "independence_note": indep.get("independence_note"),
                "family_guard_blocked_count": indep.get("family_guard_blocked_count", 0),
            },
            maker_checker_deltas=mc_deltas,
            context_packs=packs_dump,
            clauses=clauses_meta,
            registry_full_text=registry.full_text,
            disagreed_clauses=l3.disagreed_clauses,
            dispute_details=l3.dispute_details,
            quarantined_obligations=quar_dump,
            annex_summary_links=annex_links,
            extraction_incomplete=extraction_incomplete,
            failed_page_details=failed_page_details,
            blocked=False,
            findings=findings,
            pdf_path=str(pdf_path) if pdf_path else None,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            audit_verified=self.audit_log.verify_chain(),
        )
        if self.run_store is not None:
            self.run_store.save(res)
        return res
