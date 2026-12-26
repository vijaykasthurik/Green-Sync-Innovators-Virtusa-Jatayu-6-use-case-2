import re

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.fragment import TextFragment
from src.docintel.layout import FragmentStyle, StyleLookup
from src.docintel.merge import join_text, normalise_for_match

_LEVEL1_RE = re.compile(
    r"^(?:(?:Part|PART)\s+[A-Z0-9]+\b(?!\))"
    r"|(?:Chapter|CHAPTER)\s+[IVXLC0-9]+\b(?!\))"
    r"|(?:Annex(?:ure)?|ANNEX(?:URE)?)(?:\s*[-–—]\s*[A-Z0-9IVX]+|\s+[IVXLC0-9]+)\b(?!\))"
    r"|(?:Schedule|SCHEDULE)\s+[IVXLC0-9]+\b(?!\)))"
)
_TOP_TITLE_RE = re.compile(
    r"^(?:INDEX|Table of Contents|Introduction)$",
    flags=re.IGNORECASE,
)
_LEVEL2_NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(\S.*)$")
_LEVEL2_ALPHA_RE = re.compile(r"^([A-Z](?:\.\d+)?)\.\s+(\S.*)$")
_SUB_CLAUSE_RE = re.compile(r"^(?:\(([a-zA-Z]{1,3}|\d{1,3})\)|([a-zA-Z])\))\s+(\S.*)$")
_TOC_DOT_LEADER_RE = re.compile(r"\.{3,}\s*\d+$")
_TOC_INDEX_ROW_RE = re.compile(r"^\d+\s+.+\s+\d{1,3}$")
_TOC_PAGE_SUFFIX_RE = re.compile(r"\s+\d{1,3}$")


def _slugify(text: str, max_len: int = 48) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(cleaned) <= max_len:
        return cleaned or "section"
    clipped = cleaned[:max_len].rstrip("-")
    if "-" in clipped:
        clipped = clipped.rsplit("-", 1)[0]
    return clipped or cleaned[:max_len]


def _extract_sub_slug(sub: str) -> str:
    stripped = sub.strip()
    m = _SUB_CLAUSE_RE.match(stripped)
    if m:
        code = m.group(1) or m.group(2)
        return _slugify(code, max_len=16)
    return _slugify(stripped.strip("()[]"), max_len=24)


def make_clause_id(
    document_id: str,
    heading_path: list[str],
    sub: str | None,
) -> str:
    """Build a deterministic, collision-resistant clause identifier."""
    doc_slug = re.sub(r"[/.]+", "-", document_id.strip()).strip("-") or "doc"
    parts = [doc_slug]
    for heading in heading_path:
        h_slug = _slugify(heading)
        if h_slug:
            parts.append(h_slug)
    if sub is not None and sub.strip():
        parts.append(_extract_sub_slug(sub))
    elif len(parts) == 1:
        parts.append("preamble")
    return "::".join(parts)


def _clean_heading_label(text: str) -> str:
    return text.strip().rstrip(":").strip()


_ANNEX_L1_RE = re.compile(r"^annex(?:ure)?\b", flags=re.IGNORECASE)


def _is_prose_sequential_paragraph(norm: str, body: str, l1_heading: str | None) -> bool:
    """True only for real prose untitled paragraphs, never table rows, forms, or blank lines."""
    if l1_heading and _ANNEX_L1_RE.match(l1_heading.strip()):
        return False
    if "___" in norm or norm.count("_") >= 3:
        return False
    if len(body) < 50:
        return False
    if norm.count("=") >= 2:
        return False
    non_ws = [ch for ch in body if not ch.isspace()]
    if not non_ws:
        return False
    alpha = sum(ch.isalpha() for ch in non_ws)
    if (alpha / len(non_ws)) < 0.65:
        return False
    return True


def _detect_heading_level(
    text: str,
    style: FragmentStyle | None,
    in_toc: bool,
    prev_para_num: int | None = None,
    l1_heading: str | None = None,
) -> tuple[int, str, str | None] | None:
    """Return (level, heading_title, sub_label) when text opens a structural unit."""
    norm = normalise_for_match(text)
    if not norm:
        return None

    is_bold = style.is_bold if style is not None else False
    is_larger = style is not None and style.font_size > (style.page_median_size + 0.25)

    if _TOP_TITLE_RE.match(norm):
        return (1, _clean_heading_label(norm), None)

    if in_toc:
        return None

    if _LEVEL1_RE.match(norm) and not _TOC_DOT_LEADER_RE.search(norm):
        # Avoid false positives on long prose sentences mentioning "Annexure - 1 ...".
        if is_bold or is_larger or len(norm) <= 95:
            return (1, _clean_heading_label(norm), None)

    m_num = _LEVEL2_NUM_RE.match(norm)
    if m_num:
        num_part, body = m_num.groups()
        has_sub_num = "." in num_part
        is_sequential_para = (
            num_part.isdigit()
            and prev_para_num is not None
            and int(num_part) == prev_para_num + 1
            and _is_prose_sequential_paragraph(norm, body, l1_heading)
        )
        # Require bold, larger font, dotted subsection, colon heading, or the next
        # sequential paragraph number so arbitrary list items do not split a section.
        if (
            has_sub_num
            or is_bold
            or is_larger
            or norm.endswith(":")
            or is_sequential_para
            or (style is None and not norm.endswith("."))
        ):
            # Keep a concise heading title for section numbers followed by long prose
            # or untitled sequential paragraphs.
            if is_sequential_para and not (is_bold or is_larger or norm.endswith(":")):
                title = f"{num_part}."
            elif ":" in norm and norm.index(":") < 85:
                title = _clean_heading_label(norm[: norm.index(":") + 1])
            elif len(body) > 70:
                title = f"{num_part}."
            else:
                title = _clean_heading_label(norm)
            return (2, title, None)

    m_alpha = _LEVEL2_ALPHA_RE.match(norm)
    if m_alpha and (is_bold or is_larger or "." in m_alpha.group(1)):
        return (2, _clean_heading_label(norm), None)

    m_sub = _SUB_CLAUSE_RE.match(norm)
    if m_sub and not in_toc:
        code = m_sub.group(1) or m_sub.group(2)
        return (3, f"({code})", f"({code})")

    return None


def segment(
    fragments: list[TextFragment],
    document_id: str,
    styles: StyleLookup | None = None,
) -> ClauseRegistry:
    """Segment ordered fragments into deterministic Clauses with full_text offsets."""
    if not fragments:
        return ClauseRegistry(document_id=document_id, clauses=[], full_text="")

    grouped: list[tuple[list[str], str | None, list[TextFragment]]] = []
    l1_heading: str | None = None
    l2_heading: str | None = None
    active_sub: str | None = None
    current_frags: list[TextFragment] = []
    in_toc = False
    toc_page: int | None = None
    last_para_num: int | None = None

    def _current_path() -> list[str]:
        path: list[str] = []
        if l1_heading:
            path.append(l1_heading)
        if l2_heading:
            path.append(l2_heading)
        return path or ["Preamble"]

    def _flush() -> None:
        if not current_frags:
            return
        grouped.append((_current_path(), active_sub, list(current_frags)))
        current_frags.clear()

    for frag in fragments:
        style = styles.get((frag.page, frag.bbox)) if styles else None
        if in_toc and toc_page is not None and frag.page > toc_page:
            norm = normalise_for_match(frag.text)
            is_bold = style.is_bold if style is not None else False
            is_toc_entry = bool(
                _TOC_DOT_LEADER_RE.search(norm)
                or _TOC_INDEX_ROW_RE.match(norm)
                or (frag.page <= toc_page + 1 and _TOC_PAGE_SUFFIX_RE.search(norm))
                or (frag.page <= toc_page + 1 and norm.lower().startswith("annex"))
            )
            if frag.page > toc_page + 1 or (
                not is_toc_entry
                and (_TOP_TITLE_RE.match(norm) or (is_bold and _LEVEL1_RE.match(norm)))
            ):
                in_toc = False

        detected = _detect_heading_level(
            frag.text,
            style=style,
            in_toc=in_toc,
            prev_para_num=last_para_num,
            l1_heading=l1_heading,
        )
        if detected is not None:
            level, title, sub_label = detected
            _flush()
            if level == 1:
                l1_heading = title
                l2_heading = None
                active_sub = None
                last_para_num = None
                if title.lower() in ("index", "table of contents"):
                    in_toc = True
                    toc_page = frag.page
                else:
                    in_toc = False
            elif level == 2:
                l2_heading = title
                active_sub = None
                m_top = re.match(r"^(\d+)\.", title)
                if m_top and not re.match(r"^\d+\.\d+", title):
                    last_para_num = int(m_top.group(1))
            else:
                active_sub = sub_label

        current_frags.append(frag)

    _flush()

    clauses: list[Clause] = []
    seen_ids: dict[str, int] = {}
    cursor = 0
    full_parts: list[str] = []

    for base_path, sub_label, c_frags in grouped:
        c_text = join_text(c_frags)
        if not c_text:
            continue

        heading_path = [*base_path, sub_label] if sub_label else list(base_path)
        base_id = make_clause_id(document_id, base_path, sub_label)
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        clause_id = base_id if count == 1 else f"{base_id}--{count}"

        if full_parts:
            cursor += 1
        char_start = cursor
        char_end = char_start + len(c_text)
        cursor = char_end
        full_parts.append(c_text)

        clauses.append(
            Clause(
                clause_id=clause_id,
                document_id=document_id,
                heading_path=heading_path,
                text=c_text,
                fragments=c_frags,
                char_start=char_start,
                char_end=char_end,
                page_start=min(f.page for f in c_frags),
                page_end=max(f.page for f in c_frags),
            )
        )

    return ClauseRegistry(
        document_id=document_id,
        clauses=clauses,
        full_text=" ".join(full_parts),
    )
