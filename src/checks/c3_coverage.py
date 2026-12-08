"""Deterministic post-Layer-3 clause coverage detector (non-LLM)."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

from src.contracts.clause import ClauseRegistry
from src.contracts.obligation import Obligation
from src.orchestrator.escalation import Escalation, EvidenceBundle, compute_sla_status

# Strip purely structural drafting / definition boilerplate before cue scanning so
# clauses like "Paragraph 117 shall be deleted" are not mistaken for missing rules.
_STRUCTURAL_BOILERPLATE_RE = re.compile(
    r"\bshall\s+(?:be\s+(?:deleted|substituted|replaced|omitted|inserted|renumbered|called)"
    r"|have\s+the\s+same\s+meaning|mean)\b",
    re.IGNORECASE,
)

_OBLIGATION_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("banks shall ensure", re.compile(r"\bbanks?\s+shall\s+ensure\b", re.IGNORECASE)),
    ("shall not", re.compile(r"\bshall\s+not\b", re.IGNORECASE)),
    ("shall", re.compile(r"\bshall\b", re.IGNORECASE)),
    (
        "are mandated",
        re.compile(r"\b(?:are|is)\s+mandated(?:\s+not)?\b", re.IGNORECASE),
    ),
    ("must", re.compile(r"\bmust\b", re.IGNORECASE)),
    ("is required to", re.compile(r"\b(?:is|are)\s+required\s+to\b", re.IGNORECASE)),
    (
        "are advised to",
        re.compile(r"\b(?:are|is)\s+advised(?:\s+not)?\s+to\b", re.IGNORECASE),
    ),
    ("has to", re.compile(r"\b(?:has|have)\s+to\b", re.IGNORECASE)),
    ("should", re.compile(r"\bshould\b", re.IGNORECASE)),
    ("permitted", re.compile(r"\b(?:are|is)\s+permitted\b|\bmay\s+be\s+permitted\b", re.I)),
    ("prohibited", re.compile(r"\bprohibited\b", re.IGNORECASE)),
)

_LOWERCASE_MAY_RE = re.compile(r"\bmay\b")
_MAY_DATE_AFTER_RE = re.compile(r"^\s*(?:\d{1,4}\b|[-–]\s*\d{4}\b)")
_MAY_DATE_BEFORE_RE = re.compile(r"(?:\b(?:in|of|from|since|dated|on|before|after))\s+$", re.I)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.?!])\s+")


class CoverageFlag(BaseModel):
    clause_id: str
    matched_cues: list[str]
    trigger_quote: str
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None


class CoverageReport(BaseModel):
    total_clauses: int
    clauses_with_obligations: int
    clauses_with_language_no_obligation: int
    flagged_clauses: list[CoverageFlag] = Field(default_factory=list)


def _contains_modal_may(text: str) -> bool:
    for match in _LOWERCASE_MAY_RE.finditer(text):
        prefix = text[max(0, match.start() - 16) : match.start()]
        suffix = text[match.end() : match.end() + 16]
        if _MAY_DATE_BEFORE_RE.search(prefix) or _MAY_DATE_AFTER_RE.match(suffix):
            continue
        return True
    return False


def detect_obligation_language(text: str) -> tuple[list[str], str]:
    """Detect deterministic obligation-like language and return matched cues + quote."""
    if not text or not text.strip():
        return [], ""

    cleaned = _STRUCTURAL_BOILERPLATE_RE.sub(" ", text)
    cues: list[str] = []
    for label, pattern in _OBLIGATION_CUES:
        if pattern.search(cleaned):
            cues.append(label)
    if _contains_modal_may(cleaned):
        cues.append("may")

    if not cues:
        return [], ""

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(text.strip()) if s.strip()]
    trigger = ""
    for sent in sentences:
        sent_cleaned = _STRUCTURAL_BOILERPLATE_RE.sub(" ", sent)
        if any(pat.search(sent_cleaned) for _, pat in _OBLIGATION_CUES) or _contains_modal_may(
            sent_cleaned
        ):
            trigger = sent
            break
    if not trigger:
        trigger = sentences[0] if sentences else text.strip()
    return cues, trigger[:240]


def evaluate_clause_coverage(
    registry: ClauseRegistry,
    extracted_obligations: list[Obligation],
    *,
    trace_id: str = "",
    deadline: date | None = None,
) -> tuple[CoverageReport, list[Escalation]]:
    """Flag clauses carrying obligation-like language that yielded zero obligations."""
    covered_cids = {ob.clause_id for ob in extracted_obligations if ob.clause_id}
    flagged: list[CoverageFlag] = []
    escalations: list[Escalation] = []

    for clause in registry.clauses:
        if clause.clause_id in covered_cids:
            continue
        cues, trigger_quote = detect_obligation_language(clause.text)
        if not cues:
            continue

        frag = clause.fragments[0] if clause.fragments else None
        page = frag.page if frag else clause.page_start
        bbox = frag.bbox if frag else None
        flagged.append(
            CoverageFlag(
                clause_id=clause.clause_id,
                matched_cues=cues,
                trigger_quote=trigger_quote,
                page=page,
                bbox=bbox,
            )
        )
        escalations.append(
            Escalation(
                span_id=f"cov-{clause.clause_id}",
                trace_id=trace_id,
                kind="unknown_data",
                question=(
                    f"Clause '{clause.clause_id}' contains obligation language "
                    f"({', '.join(cues)}) but yielded no obligation; review for missed rule."
                ),
                evidence=EvidenceBundle(
                    quote=trigger_quote,
                    clause_id=clause.clause_id,
                    page=page,
                    bbox=bbox,
                    check_failed="C3_coverage",
                    reason=(
                        f"Obligation-like language detected with no extracted obligation: {cues}"
                    ),
                    confidence=clause.min_confidence,
                    source="OCR" if clause.has_ocr else "NATIVE",
                ),
                blocking=["coverage_review"],
                deadline=deadline,
                sla_status=compute_sla_status(deadline),
            )
        )

    report = CoverageReport(
        total_clauses=len(registry.clauses),
        clauses_with_obligations=len(covered_cids),
        clauses_with_language_no_obligation=len(flagged),
        flagged_clauses=flagged,
    )
    return report, escalations
