import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import pymupdf
from pydantic import BaseModel, Field

from src.agents.a5_adjudicator import DebateResult
from src.agents.a6_gap_analyst import ChangeIntent
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c4_applicability import Applicability, Predicate
from src.checks.c5_diff import DiffReport, RuleResolution
from src.contracts.clause import ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.obligation import Obligation
from src.orchestrator.registry import VerifiedObligationRegistry
from src.report.risk import score as compute_risk_score

DEFAULT_GOLD_PATH = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "gold" / "obligations.jsonl"
)


class Finding(BaseModel):
    finding_id: str
    obligation: Obligation
    diff: DiffReport
    change_intents: list[ChangeIntent] = Field(default_factory=list)
    risk_score: int
    is_drift: bool
    source_kind: Literal["NATIVE", "OCR"]
    min_confidence: float
    verified_by: Literal["maker_checker", "human"]
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    predicate: Predicate | None = None
    applicability: Applicability | None = None
    debate: DebateResult | None = None
    conflicts: list[str] = Field(default_factory=list)
    regulatory_conflicts: list[str] = Field(default_factory=list)
    l3_disagreements: list[str] = Field(default_factory=list)
    gate_blocks: list[str] = Field(default_factory=list)
    rule_resolution: RuleResolution | None = None
    requires_review: bool = False
    can_auto_pass: bool = True
    a5_ruling: Literal["applies", "does_not_apply", "cannot_determine"] | None = None
    a5_confidence: float | None = None
    l3_dispute_detail: dict[str, Any] | None = None
    decision_1: Literal["pending", "accepted", "rejected"] = "pending"
    decision_2: Literal["pending", "authorised", "not_authorised"] = "pending"


def assemble_findings(
    items: list[dict[str, Any]],
    registry: ClauseRegistry,
    record: DocumentRecord | None = None,
) -> list[Finding]:
    """Assemble risk-sorted Findings with full provenance from Layer 3-5 outputs."""
    from src.checks.c4_applicability import can_auto_pass as _can_auto_pass

    findings: list[Finding] = []
    for idx, item in enumerate(items, start=1):
        ob: Obligation = item["obligation"]
        diff: DiffReport = item["diff"]
        intents: list[ChangeIntent] = item.get("change_intents", [])
        clause = registry.get(ob.clause_id)
        frag = clause.fragments[0] if clause and clause.fragments else None
        risk = compute_risk_score(ob, diff, record)
        app = item.get("applicability")
        debate = item.get("debate")
        auto_pass = item.get("can_auto_pass")
        if auto_pass is None:
            auto_pass = _can_auto_pass(ob, record, applicability=app, clause=clause)
        requires_rev = item.get("requires_review")
        if requires_rev is None:
            requires_rev = bool(ob.requires_review or not auto_pass)
        a5_ruling = item.get("a5_ruling") or (debate.ruling if debate is not None else None)
        a5_conf = item.get("a5_confidence")
        if a5_conf is None and debate is not None:
            a5_conf = debate.confidence
        findings.append(
            Finding(
                finding_id=f"F-{idx:03d}",
                obligation=ob,
                diff=diff,
                change_intents=intents,
                risk_score=risk,
                is_drift=diff.has_drift,
                source_kind="OCR" if ob.has_ocr else "NATIVE",
                min_confidence=ob.min_confidence,
                verified_by=ob.verified_by,
                page=frag.page if frag else None,
                bbox=frag.bbox if frag else None,
                predicate=item.get("predicate"),
                applicability=app,
                debate=debate,
                conflicts=item.get("conflicts", []),
                regulatory_conflicts=item.get("regulatory_conflicts", []),
                l3_disagreements=item.get("l3_disagreements", []),
                gate_blocks=item.get("gate_blocks", []),
                rule_resolution=item.get("rule_resolution"),
                requires_review=requires_rev,
                can_auto_pass=bool(auto_pass),
                a5_ruling=a5_ruling,
                a5_confidence=a5_conf,
                l3_dispute_detail=item.get("l3_dispute_detail"),
            )
        )
    findings.sort(key=lambda f: f.risk_score, reverse=True)
    return findings


def record_decision_1(
    finding: Finding,
    *,
    accepted: bool,
    actor: str,
    audit_log: AuditLog,
    trace_id: str,
) -> str:
    """Gate 1 Decision 1: Are these findings correct? Separate from Decision 2."""
    finding.decision_1 = "accepted" if accepted else "rejected"
    return audit_log.append(
        AuditEvent(
            trace_id=trace_id,
            span_id=finding.finding_id,
            actor=actor,
            action="gate1_decision_1_accept_findings",
            outcome=finding.decision_1,
            payload={
                "finding_id": finding.finding_id,
                "obligation_id": finding.obligation.obligation_id,
                "accepted": accepted,
            },
        )
    )


def record_decision_2(
    finding: Finding,
    *,
    authorised: bool,
    actor: str,
    audit_log: AuditLog,
    trace_id: str,
) -> str:
    """Gate 1 Decision 2: Should work begin on changing live rules (Phase 2)?"""
    finding.decision_2 = "authorised" if authorised else "not_authorised"
    return audit_log.append(
        AuditEvent(
            trace_id=trace_id,
            span_id=finding.finding_id,
            actor=actor,
            action="gate1_decision_2_authorise_phase2",
            outcome=finding.decision_2,
            payload={
                "finding_id": finding.finding_id,
                "obligation_id": finding.obligation.obligation_id,
                "authorised": authorised,
            },
        )
    )


def submit_correction(
    finding: Finding,
    *,
    wrong_component: Literal[
        "layer2_ocr",
        "layer3_extraction",
        "layer4_predicate",
        "layer5_retrieval",
    ],
    corrected_fields: dict[str, Any],
    actor: str,
    audit_log: AuditLog,
    trace_id: str,
    gold_path: Path | None = None,
    registry: VerifiedObligationRegistry | None = None,
) -> Obligation:
    """Route a human correction: creates a new Obligation version AND appends a gold-set case."""
    new_ob = finding.obligation.model_copy(
        update={
            **corrected_fields,
            "version": finding.obligation.version + 1,
            "verified_by": "human",
        }
    )
    finding.obligation = new_ob
    if registry is not None and registry.get(new_ob.obligation_id) is not None:
        registry.add_correction_version(new_ob.obligation_id, new_ob, resolved_by=actor)

    audit_log.append(
        AuditEvent(
            trace_id=trace_id,
            span_id=finding.finding_id,
            actor=actor,
            action="correction_routed",
            outcome=wrong_component,
            payload={
                "finding_id": finding.finding_id,
                "obligation_id": new_ob.obligation_id,
                "new_version": new_ob.version,
                "wrong_component": wrong_component,
                "corrected_fields": corrected_fields,
            },
        )
    )

    target_gold = gold_path or DEFAULT_GOLD_PATH
    target_gold.parent.mkdir(parents=True, exist_ok=True)
    gold_entry = {
        "obligation": new_ob.model_dump(mode="json"),
        "wrong_component": wrong_component,
        "corrected_at": datetime.now(UTC).isoformat(),
        "corrected_by": actor,
    }
    with target_gold.open("a", encoding="utf-8") as f:
        f.write(json.dumps(gold_entry) + "\n")

    return new_ob


def render_highlighted_page(
    pdf_path: str | Path,
    page_num: int,
    bbox: tuple[float, float, float, float],
    *,
    dpi: int = 150,
) -> bytes:
    """Render a PDF page with the exact bbox highlighted in amber/red using PyMuPDF."""
    doc = pymupdf.open(str(pdf_path))
    try:
        page = doc[page_num - 1]
        rect = pymupdf.Rect(*bbox)
        annot = page.add_highlight_annot(rect)
        annot.set_colors(stroke=(1.0, 0.78, 0.1))
        annot.update()
        page.draw_rect(rect, color=(0.85, 0.25, 0.15), width=1.5)
        pix = page.get_pixmap(dpi=dpi)
        return pix.tobytes("png")
    finally:
        doc.close()
