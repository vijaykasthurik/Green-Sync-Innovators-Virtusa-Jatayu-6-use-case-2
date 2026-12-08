import re

from bs4 import BeautifulSoup

from src.contracts.document import DocumentRecord
from src.contracts.enums import RelationKind
from src.ingestion.feed import CIRCULAR_RE, FeedItem

_CIRCULAR_ANY_RE = re.compile(r"\bRBI/(?:[A-Z]+/)?\d{4}-(?:\d{4}|\d{2})/\d+\b")
_DEPT_REF_RE = re.compile(
    r"\b[A-Z]{2,6}(?:\.[A-Z]{2,8}(?:\s*&\s*[A-Z]{2,8})?){1,5}"
    r"(?:\.?No\.?)?\.?\s*\d+/\d{2,4}[.-]\d{2}[.-]\d{2,4}/\d{4}-\d{2,4}\b"
)
_NAMED_DIRECTION_RE = re.compile(
    r"(?:Reserve\s+Bank\s+of\s+India\s*\([^)]+\)\s*(?:[-–—]\s*)?[^\n.;]{0,80}?Directions?(?:,\s*\d{4})?|"
    r"Master\s+Directions?\s*[-–—:]\s*[^\n.;]{10,180}?(?=\s*\((?:Updated|hereinafter)|[.;\n]|$))",
    flags=re.IGNORECASE,
)
_CONTEXT_ONLY_RE = re.compile(
    r"\b(?:as\s+per|in\s+terms\s+of|under\s+(?:the\s+)?|vide\s+(?:our\s+|reference\s+no\.|circular)|"
    r"consolidated\s+in\s+this\s+master\s+direction|has\s+informed\s+that|"
    r"please\s+refer\s+to\s+our|specified\s+in|same\s+meaning\s+as\s+given\s+in|"
    r"given\s+in|laid\s+down\s+in|issued\s+under|meanings?\s+assigned)\b",
    flags=re.IGNORECASE,
)
_UPDATED_AS_ON_LINE_RE = re.compile(
    r"^\(?\s*updated\s+as\s+on\s+[^)]+\)?$",
    flags=re.IGNORECASE,
)
_SUPERSEDING_RE = re.compile(
    r"\b(?:in\s+supersession\s+of|supersedes?|superseding|in\s+replacement\s+of|replaces?|repeals?)\b",
    flags=re.IGNORECASE,
)
_AMENDING_RE = re.compile(
    r"\b(?:in\s+(?:partial\s+)?modification\s+of|amendment\s+to|partially\s+amends|"
    r"amends|amended|modifies|modify)\b|"
    r"\bamendment\s+directions?\b[\s\S]{0,40}\bmodif(?:y|ies)\b|"
    r"\bshall\s+be\s+(?:substituted|deleted|amended|modified)\b",
    flags=re.IGNORECASE,
)


def _normalise_title(title: str) -> str:
    cleaned = re.sub(r"\(updated\s+as\s+on\s+[^)]+\)", "", title, flags=re.IGNORECASE)
    cleaned = re.sub(r"[–—]", "-", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()
    return " ".join(cleaned.split())


def _split_sentences(text: str) -> list[str]:
    collapsed = " ".join(text.split())
    if not collapsed:
        return []
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z0-9(“\"'])", collapsed) if s.strip()]


def _extract_title_candidates(text: str) -> list[str]:
    titles: list[str] = []
    for match in _NAMED_DIRECTION_RE.finditer(text):
        cand = re.sub(r"\(updated\s+as\s+on\s+[^)]+\)", "", match.group(0), flags=re.IGNORECASE)
        cand = re.sub(r"\(hereinafter[^)]*\)", "", cand, flags=re.IGNORECASE).strip(" .,:;–—-")
        if len(_normalise_title(cand)) >= 12:
            titles.append(cand)
    return titles


def _is_placeholder_title(title: str | None) -> bool:
    if not title or not title.strip():
        return True
    cleaned = title.strip()
    return "_" in cleaned and " " not in cleaned


def _extract_self_identity(
    item: FeedItem | None,
    body_text: str,
    subject_record: DocumentRecord | None,
) -> tuple[str | None, str | None, set[str], set[str], set[str]]:
    self_doc_id = subject_record.document_id if subject_record is not None else None
    self_sha256 = subject_record.pdf_sha256 if subject_record is not None else None
    self_circs: set[str] = set()
    self_dept_refs: set[str] = set()
    self_titles: set[str] = set()

    if subject_record is not None:
        if subject_record.circular_no:
            self_circs.add(subject_record.circular_no.strip())
        if subject_record.dept_ref:
            self_dept_refs.add(" ".join(subject_record.dept_ref.split()))
        if not _is_placeholder_title(subject_record.title):
            nt = _normalise_title(subject_record.title)
            if len(nt) >= 12:
                self_titles.add(nt)

    if item is not None:
        if item.circular_no:
            self_circs.add(item.circular_no.strip())
        if item.title and not _is_placeholder_title(item.title):
            nt = _normalise_title(item.title)
            if len(nt) >= 12:
                self_titles.add(nt)

    if body_text:
        m_cut = re.search(
            r"\b(?:please\s+refer\s+to|chapter\s*[-–—]?\s*[ivx0-9]+|1\.\s+)",
            body_text,
            flags=re.IGNORECASE,
        )
        masthead = body_text[: m_cut.start()] if m_cut else body_text[:800]
        masthead = masthead[:1000]
        for pattern in (_CIRCULAR_ANY_RE, CIRCULAR_RE):
            first_c = pattern.search(masthead)
            if first_c:
                self_circs.add(first_c.group(0))
        first_d = _DEPT_REF_RE.search(masthead)
        if first_d:
            self_dept_refs.add(" ".join(first_d.group(0).split()))
        for cand_t in _extract_title_candidates(masthead):
            nt = _normalise_title(cand_t)
            if len(nt) >= 12:
                self_titles.add(nt)

    return self_doc_id, self_sha256, self_circs, self_dept_refs, self_titles


def _is_same_subject_record(
    rec: DocumentRecord,
    *,
    self_doc_id: str | None,
    self_sha256: str | None,
    self_circs: set[str],
    self_dept_refs: set[str],
    self_titles: set[str],
) -> bool:
    if self_doc_id and rec.document_id == self_doc_id:
        return True
    if self_sha256 and rec.pdf_sha256 == self_sha256:
        return True
    if self_circs and rec.circular_no and rec.circular_no.strip() in self_circs:
        return True
    if self_dept_refs and rec.dept_ref and " ".join(rec.dept_ref.split()) in self_dept_refs:
        return True
    if self_titles and not _is_placeholder_title(rec.title):
        if _normalise_title(rec.title) in self_titles:
            return True
    return False


def _match_known_records(
    circular_refs: set[str],
    title_refs: list[str],
    known: list[DocumentRecord],
    *,
    self_doc_id: str | None = None,
    self_sha256: str | None = None,
    self_circs: set[str] | None = None,
    self_dept_refs: set[str] | None = None,
    self_titles: set[str] | None = None,
) -> list[str]:
    circs = self_circs or set()
    depts = self_dept_refs or set()
    titles = self_titles or set()
    known_by_circ: dict[str, str] = {}
    known_by_title: list[tuple[str, str]] = []
    for rec in known:
        if _is_same_subject_record(
            rec,
            self_doc_id=self_doc_id,
            self_sha256=self_sha256,
            self_circs=circs,
            self_dept_refs=depts,
            self_titles=titles,
        ):
            continue
        known_by_circ[rec.document_id] = rec.document_id
        if rec.circular_no:
            known_by_circ[rec.circular_no] = rec.document_id
        if rec.dept_ref:
            known_by_circ[" ".join(rec.dept_ref.split())] = rec.document_id
        norm_t = _normalise_title(rec.title)
        if len(norm_t) >= 12:
            known_by_title.append((norm_t, rec.document_id))

    matched: set[str] = set()
    for ref in circular_refs:
        if ref in known_by_circ:
            matched.add(known_by_circ[ref])

    for raw_t in title_refs:
        nt = _normalise_title(raw_t)
        if not nt:
            continue
        for kt, doc_id in known_by_title:
            if nt == kt or nt in kt or kt in nt:
                matched.add(doc_id)

    return sorted(matched)


def resolve(
    item: FeedItem | None,
    known: list[DocumentRecord],
    body_text: str = "",
    *,
    subject_record: DocumentRecord | None = None,
) -> tuple[RelationKind, list[str]]:
    """Classify a circular/document as NEW, AMENDED, SUPERSEDING, or UNKNOWN against store."""
    plain_desc = (
        BeautifulSoup(item.description_html, "lxml").get_text(" ", strip=True)
        if (item is not None and item.description_html)
        else ""
    )
    meta_text = f"{item.title}\n{plain_desc}" if item is not None else ""
    combined = "\n".join(part for part in (meta_text, body_text) if part.strip())

    # If no readable text exists (e.g., scanned image-only PDF prior to OCR), relation is unknown.
    if not combined.strip():
        return RelationKind.UNKNOWN, []

    self_doc_id, self_sha256, self_circs, self_dept_refs, self_titles = _extract_self_identity(
        item,
        body_text,
        subject_record,
    )
    self_ids_all = set(self_circs) | set(self_dept_refs)
    if self_doc_id:
        self_ids_all.add(self_doc_id)

    # Scan opening + operative sections (excluding consolidated historical Appendix tables).
    body_head = body_text[:8000]
    appendix_idx = body_head.lower().find("\nappendix")
    if appendix_idx <= 200:
        app_m = re.search(
            r"\bAppendix\b(?:\s+S\.?\s*I\.|\s+SI\.?\s*No\.|\s+List\s+of\s+Circulars)",
            body_head,
            flags=re.IGNORECASE,
        )
        appendix_idx = app_m.start() if app_m and app_m.start() > 1500 else -1
    if appendix_idx > 200:
        body_head = body_head[:appendix_idx]
    scan_text = "\n".join(part for part in (meta_text, body_head) if part.strip())

    sentences = _split_sentences(scan_text)
    has_supersede = False
    has_amend = False
    has_unclassified_ref = False
    operative_circs: set[str] = set()
    operative_titles: list[str] = []

    for sent in sentences:
        if _UPDATED_AS_ON_LINE_RE.match(sent):
            continue
        sent_circs = {
            m.group(0) for m in _CIRCULAR_ANY_RE.finditer(sent) if m.group(0) not in self_ids_all
        }
        sent_circs.update(
            m.group(0) for m in CIRCULAR_RE.finditer(sent) if m.group(0) not in self_ids_all
        )
        sent_circs.update(
            " ".join(m.group(0).split())
            for m in _DEPT_REF_RE.finditer(sent)
            if " ".join(m.group(0).split()) not in self_ids_all
        )
        sent_titles = [
            t for t in _extract_title_candidates(sent) if _normalise_title(t) not in self_titles
        ]
        sent_sup = bool(_SUPERSEDING_RE.search(sent))
        sent_amd = bool(_AMENDING_RE.search(sent))
        sent_ctx = bool(_CONTEXT_ONLY_RE.search(sent))
        is_please_refer = bool(re.search(r"\bplease\s+refer\s+to\b", sent, flags=re.IGNORECASE))

        if sent_sup:
            has_supersede = True
            operative_circs.update(sent_circs)
            operative_titles.extend(sent_titles)
        elif sent_amd:
            has_amend = True
            operative_circs.update(sent_circs)
            operative_titles.extend(sent_titles)
        elif is_please_refer and ("hereinafter referred to as" in sent.lower()):
            # Defines the target alias ("the Directions") amended/superseded in following clauses.
            operative_circs.update(sent_circs)
            operative_titles.extend(sent_titles)
        elif (sent_circs or sent_titles) and not (sent_ctx or is_please_refer):
            # Reference to an external circular/direction without clear context/amend verb.
            has_unclassified_ref = True
            operative_circs.update(sent_circs)
            operative_titles.extend(sent_titles)

    matched = _match_known_records(
        operative_circs,
        operative_titles,
        known,
        self_doc_id=self_doc_id,
        self_sha256=self_sha256,
        self_circs=self_circs,
        self_dept_refs=self_dept_refs,
        self_titles=self_titles,
    )

    if has_supersede:
        if matched:
            return RelationKind.SUPERSEDING, matched
        if item is not None and operative_circs and not body_text.strip():
            # Preserve FeedItem behaviour when known stores only synthetic circular strings.
            return RelationKind.SUPERSEDING, sorted(operative_circs)
        return RelationKind.UNKNOWN, []

    if has_amend:
        if matched:
            return RelationKind.AMENDED, matched
        if item is not None and operative_circs and not body_text.strip():
            return RelationKind.AMENDED, sorted(operative_circs)
        return RelationKind.UNKNOWN, []

    if has_unclassified_ref:
        return RelationKind.UNKNOWN, []

    return RelationKind.NEW, []
