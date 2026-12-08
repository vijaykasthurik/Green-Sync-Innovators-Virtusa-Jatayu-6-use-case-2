from pathlib import Path

import pymupdf

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.layout import extract_native_fragments_with_styles
from src.docintel.merge import strip_running_headers
from src.docintel.segment import make_clause_id, segment

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")


def _extract_kvb_clean() -> tuple[list[TextFragment], dict]:
    doc = pymupdf.open(FIXTURE_KVB)
    pages: list[list[TextFragment]] = []
    all_styles: dict = {}
    try:
        for page in doc:
            frags, styles = extract_native_fragments_with_styles(page)
            pages.append(frags)
            all_styles.update(styles)
    finally:
        doc.close()
    cleaned_pages = strip_running_headers(pages)
    flat = [f for p in cleaned_pages for f in p]
    return flat, all_styles


def test_make_clause_id_deterministic_format() -> None:
    cid = make_clause_id(
        "RBI/2025-26/170",
        ["Part A", "9. Concessions to MSMEs"],
        "(h)",
    )
    assert cid == "RBI-2025-26-170::part-a::9-concessions-to-msmes::h"
    assert make_clause_id("RBI/2025-26/170", ["Part A", "9. Concessions to MSMEs"], "(h)") == cid


def test_segment_is_deterministic_and_preserves_offsets() -> None:
    fragments, styles = _extract_kvb_clean()
    reg_a = segment(fragments, "KVB-MSME-2026-09", styles=styles)
    reg_b = segment(fragments, "KVB-MSME-2026-09", styles=styles)

    assert [c.clause_id for c in reg_a.clauses] == [c.clause_id for c in reg_b.clauses]
    assert len(set(c.clause_id for c in reg_a.clauses)) == len(reg_a.clauses)
    for clause in reg_a.clauses:
        assert reg_a.full_text[clause.char_start : clause.char_end] == clause.text


def test_kvb_paragraph_9h_prepayment_and_find_quote() -> None:
    fragments, styles = _extract_kvb_clean()
    registry = segment(fragments, "KVB-MSME-2026-09", styles=styles)

    hits = registry.find_quote("bank shall not levy any pre-payment charges")
    assert len(hits) == 1
    cid, offset = hits[0]
    clause = registry.get(cid)
    assert clause is not None
    assert clause.page_start == 10
    assert any("9." in h or "Concessions" in h for h in clause.heading_path)
    assert clause.heading_path[-1] == "(h)"
    assert "bank shall not levy any pre-payment charges" in " ".join(clause.text[offset:].split())

    # Multi-line / extra-whitespace exact quote still grounds.
    ws_hits = registry.find_quote("bank   shall not\nlevy any pre-payment charges")
    assert ws_hits == hits

    # Paraphrase MUST fail (empty list).
    assert registry.find_quote("the bank will not charge for prepayment") == []
    # Case / dash alteration MUST fail.
    assert registry.find_quote("Bank shall not levy any pre-payment charges") == []
    assert registry.find_quote("bank shall not levy any pre–payment charges") == []


def test_find_quote_maps_offset_back_when_whitespace_collapsed() -> None:
    frag = TextFragment(
        text="Clause  text   bank\nshall not  levy",
        page=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source=SourceKind.NATIVE,
        confidence=1.0,
        ocr_engine=None,
        block_index=0,
    )
    c = Clause(
        clause_id="DOC::1",
        document_id="DOC",
        heading_path=["1."],
        text=frag.text,
        fragments=[frag],
        char_start=0,
        char_end=len(frag.text),
        page_start=1,
        page_end=1,
    )
    reg = ClauseRegistry(document_id="DOC", clauses=[c], full_text=c.text)
    hits = reg.find_quote("bank shall not levy")
    assert len(hits) == 1
    _, off = hits[0]
    assert c.text[off:].startswith("bank\nshall not  levy")
    assert reg.find_quote("") == []
    assert reg.find_quote("   ") == []
