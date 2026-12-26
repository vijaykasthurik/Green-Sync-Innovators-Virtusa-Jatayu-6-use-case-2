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


def test_untitled_sequential_numbered_paragraphs_split_into_own_clauses() -> None:
    """Phase 5(a): untitled paragraphs (4., 5., 6., 9., 10.) must not merge into ::3 or ::8."""
    from src.docintel.layout import FragmentStyle

    def _f(text: str, y: float, bold: bool = False) -> tuple[TextFragment, FragmentStyle]:
        bbox = (50.0, y, 550.0, y + 14.0)
        frag = TextFragment(
            text=text,
            page=1,
            bbox=bbox,
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=int(y),
        )
        style = FragmentStyle(is_bold=bold, font_size=12.0, page_median_size=12.0)
        return frag, style

    items = [
        _f(
            "3. Collateral-free loans. Banks shall not accept collateral security in the case of loans up to Rs. 20 lakh.",
            100.0,
            bold=True,
        ),
        _f(
            "4. Banks may, on the basis of the good track record, increase the limit up to Rs. 50 lakh.",
            120.0,
        ),
        _f(
            "5. Banks shall cover all eligible collateral-free loans under the Credit Guarantee scheme.",
            140.0,
        ),
        _f(
            "6. Where collateral security has been obtained, banks shall release documents within 30 days.",
            160.0,
        ),
        _f(
            "7. Rejection of applications. Banks shall communicate reasons within 7 working days.",
            180.0,
            bold=True,
        ),
        _f(
            "8. Effective date. These Directions shall come into force with immediate effect.",
            200.0,
            bold=True,
        ),
        _f(
            "9. Banks shall review their MSE lending policy and place it before their Board within three months.",
            220.0,
        ),
        _f("10. All other instructions in the Master Direction remain unchanged.", 240.0),
    ]
    frags = [f for f, _ in items]
    styles = {(f.page, f.bbox): st for f, st in items}
    reg = segment(frags, "TEST-AMD3", styles=styles)
    ids = [c.clause_id for c in reg.clauses]
    for n in range(3, 11):
        assert f"TEST-AMD3::{n}" in ids, f"Missing clause TEST-AMD3::{n} in {ids}"
    for c in reg.clauses:
        assert reg.full_text[c.char_start : c.char_end] == c.text


def test_numbered_list_inside_paragraph_does_not_split_level2_clause() -> None:
    """An embedded non-sequential '1.' item inside paragraph 5 must NOT create a new level-2 clause."""
    from src.docintel.layout import FragmentStyle

    def _f(text: str, y: float, bold: bool = False) -> tuple[TextFragment, FragmentStyle]:
        bbox = (50.0, y, 550.0, y + 14.0)
        frag = TextFragment(
            text=text,
            page=1,
            bbox=bbox,
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=int(y),
        )
        style = FragmentStyle(is_bold=bold, font_size=12.0, page_median_size=12.0)
        return frag, style

    items = [
        _f("5. Record keeping. Banks shall retain the following documents:", 100.0, bold=True),
        _f("1. Copy of the signed sanction letter.", 120.0),
        _f("2. Proof of collateral release.", 140.0),
    ]
    frags = [f for f, _ in items]
    styles = {(f.page, f.bbox): st for f, st in items}
    reg = segment(frags, "TEST-LIST", styles=styles)
    ids = [c.clause_id for c in reg.clauses]
    # Neither "1." nor "2." may split out as a top-level clause inside paragraph 5.
    assert ids == ["TEST-LIST::5-record-keeping-banks-shall-retain-the"]
    assert "Copy of the signed sanction letter." in reg.clauses[0].text
    assert "Proof of collateral release." in reg.clauses[0].text


def test_sequential_rule_skips_annex_table_form_blank_and_short_lines() -> None:
    """Table rows, form fields, blank signature lines, and short labels must NOT become clauses."""
    from src.docintel.layout import FragmentStyle

    def _f(text: str, y: float, bold: bool = False) -> tuple[TextFragment, FragmentStyle]:
        bbox = (50.0, y, 550.0, y + 14.0)
        frag = TextFragment(
            text=text,
            page=1,
            bbox=bbox,
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=int(y),
        )
        style = FragmentStyle(is_bold=bold, font_size=12.0, page_median_size=12.0)
        return frag, style

    items = [
        _f("ANNEX - II Rates at a quick glance", 80.0, bold=True),
        _f("3. Vehicle Loan", 100.0, bold=True),
        _f(
            "4. Educational Up to Rs. 4.00 lakhs Rs. 4.00 lakhs up to Rs. 20 lakhs Inward = Outward =",
            120.0,
        ),
        _f("5. Present Monthly Income/ Salary", 140.0),
        _f("6. _______________________________", 160.0),
        _f("Part B Framework for Revival", 200.0, bold=True),
        _f("8. Restructuring conditions.", 220.0, bold=True),
        _f(
            "9. If the lenders' sacrifice is not fully compensated by way of issuance of equities, the right of recompense clause may be incorporated.",
            240.0,
        ),
    ]
    frags = [f for f, _ in items]
    styles = {(f.page, f.bbox): st for f, st in items}
    reg = segment(frags, "TEST-GUARD", styles=styles)
    ids = [c.clause_id for c in reg.clauses]
    # None of the annex table/form/blank lines split out
    assert not any("::4" in cid or "::5" in cid or "::6" in cid for cid in ids), ids
    # Real untitled prose paragraph outside Annex DOES split out
    assert any(cid.endswith("::9") for cid in ids), ids
