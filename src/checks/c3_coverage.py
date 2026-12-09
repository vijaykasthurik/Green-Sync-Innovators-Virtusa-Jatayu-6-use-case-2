"""Deterministic post-Layer-3 clause coverage detector (non-LLM)."""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from src.contracts.clause import Clause, ClauseRegistry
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

_ROMAN_SEQ = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x")
_ALPHA_SEQ = ("a", "b", "c", "d", "e", "f", "g", "h")
_ROMAN_PAREN_RE = re.compile(r"(?:^|(?<=[\s,;:(]))\(?(i|ii|iii|iv|v|vi|vii|viii|ix|x)\)")
_ROMAN_DOT_RE = re.compile(r"(?:^|(?<=[\s,;]))(i|ii|iii|iv|v|vi)\.(?=\s+)(?!e\.)")
_ALPHA_PAREN_RE = re.compile(r"(?:^|(?<=[\s,;:(]))\(?([a-h])\)")
_NUM_PAREN_RE = re.compile(r"(?:^|(?<=[\s,;:(]))\(?([1-9]|1[0-2])\)(?=\s+)")
_LIST_START_RE = re.compile(
    r"^\s*\(?(?:i|ii|iii|iv|v|vi|a|b|c|d|e|f|g|h|[1-9]|1[0-2])\)",
)


class CoverageFlag(BaseModel):
    clause_id: str
    matched_cues: list[str]
    trigger_quote: str
    page: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    coverage_status: Literal["missing", "partial"] = "missing"
    enumerated_item_count: int = 0
    extracted_obligation_count: int = 0
    inherited_from_parent: str | None = None


class CoverageReport(BaseModel):
    total_clauses: int
    clauses_with_obligations: int
    clauses_with_language_no_obligation: int
    clauses_partial_coverage: int = 0
    partial_flagged_clauses: list[CoverageFlag] = Field(default_factory=list)
    flagged_clauses: list[CoverageFlag] = Field(default_factory=list)


def _sequential_count(tokens: list[str], alphabet: tuple[str, ...]) -> int:
    """Count longest contiguous ordered enumeration starting from alphabet[0]."""
    if not tokens:
        return 0
    idx = 0
    for tok in tokens:
        if idx < len(alphabet) and tok == alphabet[idx]:
            idx += 1
    return idx if idx >= 2 else 0


def _count_enumerated_items(text: str) -> int:
    """Count distinct sequential enumerated items (i), ii), (a), (b), 1), 2)) inside a clause."""
    if not text or not text.strip():
        return 0
    roman_p = _sequential_count(_ROMAN_PAREN_RE.findall(text), _ROMAN_SEQ)
    roman_d = _sequential_count(_ROMAN_DOT_RE.findall(text), _ROMAN_SEQ[:6])
    alpha_p = _sequential_count(_ALPHA_PAREN_RE.findall(text), _ALPHA_SEQ)
    num_seq = tuple(str(n) for n in range(1, 13))
    num_p = _sequential_count(_NUM_PAREN_RE.findall(text), num_seq)
    return max(roman_p, roman_d, alpha_p, num_p)


def _extract_lead_in_sentence(parent_text: str) -> str:
    """Return the trailing lead-in sentence introducing sub-clauses (typically ending in ':')."""
    stripped = parent_text.strip()
    if not stripped:
        return ""
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(stripped) if s.strip()]
    if sentences and sentences[-1].rstrip().endswith(":"):
        return sentences[-1][-240:]
    if ":" in stripped[-260:]:
        tail = stripped[-260:]
        colon_pos = tail.rfind(":")
        start_pos = max(tail.rfind(".", 0, colon_pos) + 1, 0)
        return tail[start_pos : colon_pos + 1].strip()
    return sentences[-1][-240:] if sentences else stripped[-240:]


def _resolve_parent_lead_in(
    idx: int,
    clauses: list[Clause],
    by_id: dict[str, Clause],
) -> tuple[str | None, list[str], str]:
    """Look up parent/introducing lead-in modal cues for a sub-clause lacking its own cue."""
    clause = clauses[idx]
    looks_like_child = bool(
        len(clause.heading_path) >= 2
        or "::" in clause.clause_id
        or _LIST_START_RE.match(clause.text)
    )
    if not looks_like_child:
        return None, [], ""

    candidates: list[Clause] = []
    if "::" in clause.clause_id:
        parent_id = clause.clause_id.rsplit("::", 1)[0]
        if parent_id != clause.clause_id and parent_id in by_id:
            candidates.append(by_id[parent_id])

    # Also check nearest earlier clause ending in ':' within the same top-level heading
    section_root = clause.heading_path[0] if clause.heading_path else None
    for j in range(idx - 1, max(-1, idx - 6), -1):
        prev = clauses[j]
        if section_root is not None and (
            not prev.heading_path or prev.heading_path[0] != section_root
        ):
            break
        if prev.text.rstrip().endswith(":") and prev not in candidates:
            candidates.append(prev)
            break

    for cand in candidates:
        lead_in = _extract_lead_in_sentence(cand.text)
        cues, trig = detect_obligation_language(lead_in)
        if cues:
            return cand.clause_id, cues, trig
    return None, [], ""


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
    """Flag clauses with missed obligations (missing cues or partial multi-item extraction)."""
    ob_counts: dict[str, int] = {}
    for ob in extracted_obligations:
        if ob.clause_id:
            ob_counts[ob.clause_id] = ob_counts.get(ob.clause_id, 0) + 1

    by_id: dict[str, Clause] = {c.clause_id: c for c in registry.clauses}
    flagged: list[CoverageFlag] = []
    partial_flagged: list[CoverageFlag] = []
    escalations: list[Escalation] = []
    missing_count = 0

    for idx, clause in enumerate(registry.clauses):
        extracted_count = ob_counts.get(clause.clause_id, 0)
        enum_count = _count_enumerated_items(clause.text)
        cues, trigger_quote = detect_obligation_language(clause.text)
        inherited_from: str | None = None
        if not cues:
            inherited_from, parent_cues, parent_trigger = _resolve_parent_lead_in(
                idx, registry.clauses, by_id
            )
            if parent_cues:
                cues = [f"{c} (inherited)" for c in parent_cues]
                trigger_quote = (f"{parent_trigger} -> {clause.text.strip()[:140]}")[:240]

        frag = clause.fragments[0] if clause.fragments else None
        page = frag.page if frag else clause.page_start
        bbox = frag.bbox if frag else None

        if extracted_count == 0:
            if not cues:
                continue
            missing_count += 1
            flag = CoverageFlag(
                clause_id=clause.clause_id,
                matched_cues=cues,
                trigger_quote=trigger_quote,
                page=page,
                bbox=bbox,
                coverage_status="missing",
                enumerated_item_count=enum_count,
                extracted_obligation_count=0,
                inherited_from_parent=inherited_from,
            )
            flagged.append(flag)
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
                            "Obligation-like language detected with no "
                            f"extracted obligation: {cues}"
                        ),
                        confidence=clause.min_confidence,
                        source="OCR" if clause.has_ocr else "NATIVE",
                    ),
                    blocking=["coverage_review"],
                    deadline=deadline,
                    sla_status=compute_sla_status(deadline),
                )
            )
        elif enum_count >= 2 and extracted_count < enum_count and cues:
            flag = CoverageFlag(
                clause_id=clause.clause_id,
                matched_cues=cues,
                trigger_quote=trigger_quote or clause.text.strip()[:240],
                page=page,
                bbox=bbox,
                coverage_status="partial",
                enumerated_item_count=enum_count,
                extracted_obligation_count=extracted_count,
                inherited_from_parent=inherited_from,
            )
            flagged.append(flag)
            partial_flagged.append(flag)
            escalations.append(
                Escalation(
                    span_id=f"cov-partial-{clause.clause_id}",
                    trace_id=trace_id,
                    kind="unknown_data",
                    question=(
                        f"Clause '{clause.clause_id}' contains {enum_count} enumerated sub-items "
                        f"but yielded only {extracted_count} obligation(s); verify partial miss."
                    ),
                    evidence=EvidenceBundle(
                        quote=trigger_quote or clause.text.strip()[:240],
                        clause_id=clause.clause_id,
                        page=page,
                        bbox=bbox,
                        check_failed="C3_coverage",
                        reason=(
                            f"Partial extraction: {extracted_count} obligation(s) extracted "
                            f"across {enum_count} enumerated items (cues={cues})"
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
        clauses_with_obligations=len(ob_counts),
        clauses_with_language_no_obligation=missing_count,
        clauses_partial_coverage=len(partial_flagged),
        partial_flagged_clauses=partial_flagged,
        flagged_clauses=flagged,
    )
    return report, escalations
