"""Reference closure checking extending outward from ``src.ingestion.relation``.

Walks paragraph/clause references, annexure/appendix pointers, circular/department
identifiers, and amendment/supersession chains out of a document. Produces a
``ClosureReport`` naming every unresolved reference and whether the corpus is
complete.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.contracts.document import DocumentRecord
from src.ingestion import relation

ReferenceStatus = Literal["present", "absent", "unresolvable"]
ReferenceKind = Literal["circular", "department_ref", "direction", "paragraph", "annexure"]

_PARA_OF_DIRECTION_RE = re.compile(
    r"\b(?:as\s+per\s+|in\s+terms\s+of\s+|vide\s+|under\s+)?"
    r"(?:paragraph|para|clause|section)\s+"
    r"(?P<num>\d+(?:\.\d+)*(?:\([a-z0-9ivx]+\))*)"
    r"(?:\s+of\s+(?:the\s+)?(?P<target>(?:Master\s+Direction|Direction|Circular|Policy)"
    r"(?:\s+dated\s+[\w\s,.-]+?\d{4})?))?",
    flags=re.IGNORECASE,
)

_ANNEXURE_RE = re.compile(
    r"\b(?P<kind>Annexure|Appendix)\s*[-–—]?\s*(?P<id>[IVX]{1,5}|[A-Z]|\d+)\b",
    flags=re.IGNORECASE,
)

_ANNEXURE_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?P<kind>Annexure|Appendix)\s*[-–—]?\s*(?P<id>[IVX]{1,5}|[A-Z]|\d+)\b",
    flags=re.IGNORECASE,
)

_VAGUE_ANNEXURE_RE = re.compile(
    r"\b(?:the|attached|enclosed|aforesaid)\s+(?:annexure|appendix)\b",
    flags=re.IGNORECASE,
)


class ReferenceEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ref_id: str
    kind: ReferenceKind
    raw_text: str
    status: ReferenceStatus
    matched_document_id: str | None = None
    reason: str


class ClosureReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str
    relation_kind: str
    references: list[ReferenceEntry] = Field(default_factory=list)
    unresolved: list[ReferenceEntry] = Field(default_factory=list)
    missing_names: list[str] = Field(default_factory=list)
    corpus_complete: bool = True


def _build_known_index(
    known_documents: Sequence[DocumentRecord],
) -> tuple[dict[str, str], list[tuple[str, str]]]:
    by_id: dict[str, str] = {}
    by_title: list[tuple[str, str]] = []
    for rec in known_documents:
        by_id[rec.document_id] = rec.document_id
        if rec.circular_no:
            by_id[rec.circular_no.strip()] = rec.document_id
        if rec.dept_ref:
            by_id[" ".join(rec.dept_ref.split())] = rec.document_id
        nt = relation._normalise_title(rec.title)
        if len(nt) >= 12:
            by_title.append((nt, rec.document_id))
    return by_id, by_title


def _available_annexures(body_text: str, extra_headings: Sequence[str] = ()) -> set[str]:
    found: set[str] = set()
    for m in _ANNEXURE_HEADING_RE.finditer(body_text):
        found.add(f"{m.group('kind').lower()}:{m.group('id').lower()}")
    for item in extra_headings:
        found.add(item.strip().lower())
    return found


def build_closure_report(
    document_id: str,
    body_text: str,
    known_documents: Sequence[DocumentRecord] = (),
    *,
    subject_record: DocumentRecord | None = None,
    present_annexures: Sequence[str] = (),
) -> ClosureReport:
    """Walk outward references from ``body_text`` and return a ``ClosureReport``.

    Reuses ``src.ingestion.relation.resolve`` for document-level relation
    classification and extends it with paragraph pointers, annexure pointers,
    and explicit present/absent/unresolvable status tracking.
    """
    rel_kind, matched_ids = relation.resolve(
        None,
        list(known_documents),
        body_text=body_text,
        subject_record=subject_record,
    )
    by_id, by_title = _build_known_index(known_documents)
    self_ids = {document_id}
    if subject_record is not None:
        self_ids.add(subject_record.document_id)
        if subject_record.circular_no:
            self_ids.add(subject_record.circular_no.strip())
        if subject_record.dept_ref:
            self_ids.add(" ".join(subject_record.dept_ref.split()))

    refs: list[ReferenceEntry] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add(entry: ReferenceEntry) -> None:
        key = (entry.kind, entry.ref_id.lower())
        if key not in seen_keys:
            seen_keys.add(key)
            refs.append(entry)

    # 1. Circular number references (reusing relation._CIRCULAR_ANY_RE)
    for m in relation._CIRCULAR_ANY_RE.finditer(body_text):
        tok = m.group(0).strip()
        if tok in self_ids:
            continue
        matched = by_id.get(tok)
        if matched:
            _add(
                ReferenceEntry(
                    ref_id=tok,
                    kind="circular",
                    raw_text=tok,
                    status="present",
                    matched_document_id=matched,
                    reason="matched in known corpus",
                )
            )
        else:
            _add(
                ReferenceEntry(
                    ref_id=tok,
                    kind="circular",
                    raw_text=tok,
                    status="absent",
                    reason="referenced circular not loaded in corpus",
                )
            )

    # 2. Department reference codes (reusing relation._DEPT_REF_RE)
    for m in relation._DEPT_REF_RE.finditer(body_text):
        tok = " ".join(m.group(0).split())
        if tok in self_ids:
            continue
        matched = by_id.get(tok)
        _add(
            ReferenceEntry(
                ref_id=tok,
                kind="department_ref",
                raw_text=tok,
                status="present" if matched else "absent",
                matched_document_id=matched,
                reason="matched in known corpus"
                if matched
                else "referenced department circular not loaded in corpus",
            )
        )

    # 3. Named Master Directions / Directions (reusing relation._NAMED_DIRECTION_RE)
    for m in relation._NAMED_DIRECTION_RE.finditer(body_text):
        raw = m.group(0).strip(" .,:;–—-")
        nt = relation._normalise_title(raw)
        if len(nt) < 12:
            continue
        matched = next(
            (doc_id for kt, doc_id in by_title if nt == kt or nt in kt or kt in nt),
            None,
        )
        if matched is None and matched_ids:
            # Avoid false absent if relation.resolve already linked this exact target
            if any(
                relation._normalise_title(d.title) in nt or nt in relation._normalise_title(d.title)
                for d in known_documents
                if d.document_id in matched_ids
            ):
                matched = matched_ids[0]
        _add(
            ReferenceEntry(
                ref_id=raw,
                kind="direction",
                raw_text=raw,
                status="present" if matched else "absent",
                matched_document_id=matched,
                reason="matched in known corpus"
                if matched
                else "referenced direction not loaded in corpus",
            )
        )

    # 4. Paragraph / clause pointers (e.g. "as per paragraph 4.2 of the Master Direction dated...")
    for m in _PARA_OF_DIRECTION_RE.finditer(body_text):
        raw = " ".join(m.group(0).split())
        num = m.group("num")
        target = (m.group("target") or "").strip()
        if not target:
            continue
        # If target mentions a date or generic name without matching any known document title
        nt = relation._normalise_title(target)
        matched = next((doc_id for kt, doc_id in by_title if nt and (nt in kt or kt in nt)), None)
        if matched:
            status: ReferenceStatus = "present"
            reason = f"paragraph {num} target matched in corpus"
        elif "dated" in target.lower():
            status = "absent"
            reason = f"paragraph {num} target document not loaded in corpus"
        else:
            status = "unresolvable"
            reason = f"paragraph {num} points to an unnamed document"
        _add(
            ReferenceEntry(
                ref_id=raw,
                kind="paragraph",
                raw_text=raw,
                status=status,
                matched_document_id=matched,
                reason=reason,
            )
        )

    # 5. Annexure / Appendix pointers
    available_ann = _available_annexures(body_text, present_annexures)
    for m in _ANNEXURE_RE.finditer(body_text):
        kind_tok = m.group("kind").capitalize()
        id_tok = m.group("id")
        ref_key = f"{kind_tok.lower()}:{id_tok.lower()}"
        label = f"{kind_tok} {id_tok}"
        is_present = ref_key in available_ann
        # Skip if this exact match is only a standalone heading at start of a line
        start = m.start()
        if start == 0 or body_text[start - 1] == "\n":
            continue
        _add(
            ReferenceEntry(
                ref_id=label,
                kind="annexure",
                raw_text=m.group(0).strip(),
                status="present" if is_present else "absent",
                matched_document_id=document_id if is_present else None,
                reason="annexure heading present in document"
                if is_present
                else "referenced annexure is missing from corpus",
            )
        )

    for m in _VAGUE_ANNEXURE_RE.finditer(body_text):
        raw = " ".join(m.group(0).split())
        _add(
            ReferenceEntry(
                ref_id=raw,
                kind="annexure",
                raw_text=raw,
                status="unresolvable",
                reason="generic annexure pointer lacks an explicit identifier",
            )
        )

    unresolved = [r for r in refs if r.status != "present"]
    missing_names = [r.ref_id for r in unresolved]
    return ClosureReport(
        document_id=document_id,
        relation_kind=rel_kind.value,
        references=refs,
        unresolved=unresolved,
        missing_names=missing_names,
        corpus_complete=len(unresolved) == 0,
    )


def annotate_comparison_closure(
    comparison: dict[str, Any],
    report: ClosureReport,
) -> dict[str, Any]:
    """Attach ``corpus_complete`` and ``missing_references`` onto a comparison payload."""
    out = dict(comparison)
    out["corpus_complete"] = report.corpus_complete
    out["missing_references"] = list(report.missing_names)
    return out
