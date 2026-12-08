import hashlib
import re

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.errors import DocIntelError

_CIRCULAR_RE = re.compile(r"\bRBI/(?:[A-Z]+/)?\d{4}-(?:\d{4}|\d{2})/\d+\b")
_DEPT_RE = re.compile(
    r"\b([A-Z]{2,6})(?:\.[A-Z]{2,8}(?:\s*&\s*[A-Z]{2,8})?){1,5}"
    r"(?:\.?No\.?)?\.?\s*\d+/\d{2,4}[.-]\d{2}[.-]\d{2,4}/\d{4}-\d{2,4}\b"
)
_FULL_DATE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s+\d{1,2},\s+\d{4}\b"
)
_MONTH_YEAR_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|"
    r"September|October|November|December)\s*[-–]\s*\d{4}\b"
)
_DEF_RE = re.compile(
    r"^(?:\(\d+\)\s+)?([A-Z][A-Za-z0-9\s\-/()]{1,50}?)\s+" r"(?:means|shall mean|refers to)\s+(.+)$"
)


_URL_OR_CONTACT_RE = re.compile(
    r"(?:https?://|www\.|\b[A-Za-z0-9.-]+\.(?:org\.in|co\.in|gov\.in|nic\.in|org|com|in)\b|@)",
    re.IGNORECASE,
)


def extract_document_meta(registry: ClauseRegistry) -> dict[str, str]:
    """Derive deterministic document_meta fields from opening clauses without I/O."""
    head_text = " ".join(c.text for c in registry.clauses[:3])[:4000]
    circ_match = _CIRCULAR_RE.search(head_text)
    circular_no = (
        circ_match.group(0)
        if circ_match
        else (registry.document_id if registry.document_id.startswith("RBI/") else "")
    )

    dept_code = ""
    if circular_no and circular_no.count("/") >= 3:
        dept_code = circular_no.split("/")[1]
    else:
        dept_match = _DEPT_RE.search(head_text)
        if dept_match:
            dept_code = dept_match.group(1)

    date_match = _FULL_DATE_RE.search(head_text) or _MONTH_YEAR_RE.search(head_text)
    issue_date = date_match.group(0) if date_match else ""

    subject = ""
    if registry.clauses:
        first_frags = registry.clauses[0].fragments
        for frag in first_frags:
            txt = frag.text.strip()
            if (
                len(txt) >= 12
                and "RESERVE BANK" not in txt.upper()
                and not _URL_OR_CONTACT_RE.search(txt)
                and not _CIRCULAR_RE.search(txt)
                and not _DEPT_RE.search(txt)
                and not _FULL_DATE_RE.search(txt)
                and not _MONTH_YEAR_RE.search(txt)
                and not txt.lstrip("_=- ").startswith("All ")
                and any(ch.isascii() and ch.isalpha() for ch in txt)
            ):
                subject = txt
                break
    if not subject:
        subject = registry.document_id

    return {
        "circular_no": circular_no,
        "dept_code": dept_code,
        "issue_date": issue_date,
        "subject": subject,
    }


def extract_defined_terms(
    registry: ClauseRegistry,
    relevant_text: str = "",
    max_terms: int = 20,
) -> dict[str, str]:
    """Pull term -> definition entries from definition clauses or matching sentences."""
    candidates: dict[str, str] = {}
    for clause in registry.clauses:
        in_def_section = any("definition" in h.lower() for h in clause.heading_path)
        for frag in clause.fragments:
            m = _DEF_RE.match(frag.text.strip())
            if m:
                term, definition = m.group(1).strip(), m.group(2).strip()
                if term and definition and (in_def_section or len(term.split()) <= 6):
                    candidates.setdefault(term, definition)

    if not candidates:
        return {}

    if relevant_text:
        rel_lower = relevant_text.lower()
        matched = {k: v for k, v in candidates.items() if k.lower() in rel_lower}
        if matched:
            return {k: matched[k] for k in sorted(matched)[:max_terms]}

    return {k: candidates[k] for k in sorted(candidates)[:max_terms]}


def build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack:
    """Assemble an isolated ContextPack for A2 without any A1 outputs or hints."""
    index_by_id = {c.clause_id: idx for idx, c in enumerate(registry.clauses)}
    target_indices: list[int] = []
    seen_target_ids: set[str] = set()

    for cid in clause_ids:
        if cid not in index_by_id:
            raise DocIntelError("pack", f"unknown clause_id: {cid}")
        if cid not in seen_target_ids:
            seen_target_ids.add(cid)
            target_indices.append(index_by_id[cid])

    target_clauses: list[Clause] = [registry.clauses[idx] for idx in target_indices]

    target_set = set(target_indices)
    neighbour_indices = sorted(
        {
            idx + delta
            for idx in target_indices
            for delta in (-1, 1)
            if 0 <= (idx + delta) < len(registry.clauses)
        }
        - target_set
    )
    neighbour_clauses: list[Clause] = [registry.clauses[idx] for idx in neighbour_indices]

    relevant_text = " ".join(c.text for c in [*target_clauses, *neighbour_clauses])
    defined_terms = extract_defined_terms(registry, relevant_text=relevant_text)
    document_meta = extract_document_meta(registry)

    doc_slug = re.sub(r"[^a-z0-9]+", "-", registry.document_id.lower()).strip("-") or "doc"
    key = f"{registry.document_id}::{'|'.join(c.clause_id for c in target_clauses)}"
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    pack_num = int(digest[:8], 16) % 10000

    return ContextPack(
        pack_id=f"CP-{doc_slug}-{pack_num:04d}",
        document_id=registry.document_id,
        target_clauses=target_clauses,
        neighbour_clauses=neighbour_clauses,
        defined_terms=defined_terms,
        document_meta=document_meta,
    )
