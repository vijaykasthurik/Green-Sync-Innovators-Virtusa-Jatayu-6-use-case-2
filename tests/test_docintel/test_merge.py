from pathlib import Path

import pymupdf

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.layout import extract_native_fragments, sort_reading_order
from src.docintel.merge import (
    join_text,
    merge_page,
    normalise_for_match,
    strip_running_headers,
)

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")


def _frag(
    text: str,
    page: int = 1,
    bbox: tuple[float, float, float, float] = (72.0, 100.0, 400.0, 120.0),
    source: SourceKind = SourceKind.NATIVE,
    block_index: int = 0,
) -> TextFragment:
    return TextFragment(
        text=text,
        page=page,
        bbox=bbox,
        source=source,
        confidence=1.0 if source is SourceKind.NATIVE else 0.92,
        ocr_engine=None if source is SourceKind.NATIVE else "rapidocr",
        block_index=block_index,
    )


def test_merge_page_interleaves_by_reading_order_and_assigns_block_index() -> None:
    native_top = _frag("Annexure - 1", page=25, bbox=(72.0, 53.8, 450.0, 67.2), block_index=0)
    native_bot = _frag(
        "Notes below table", page=25, bbox=(72.0, 705.0, 300.0, 720.0), block_index=1
    )
    ocr_mid = _frag(
        "1 | Brass | Haryana | Jagadhari",
        page=25,
        bbox=(72.0, 80.6, 543.7, 693.5),
        source=SourceKind.OCR,
        block_index=0,
    )

    merged = merge_page([native_bot, native_top], [ocr_mid])
    assert [f.text for f in merged] == [
        "Annexure - 1",
        "1 | Brass | Haryana | Jagadhari",
        "Notes below table",
    ]
    assert [f.block_index for f in merged] == [0, 1, 2]
    assert merged[1].source is SourceKind.OCR
    assert merged[1].ocr_engine == "rapidocr"


def test_sort_reading_order_handles_same_line_left_to_right() -> None:
    right = _frag("Right col", bbox=(320.0, 100.0, 520.0, 118.0))
    left = _frag("Left col", bbox=(72.0, 101.0, 260.0, 119.0))
    below = _frag("Next line", bbox=(72.0, 140.0, 520.0, 158.0))

    ordered = sort_reading_order([below, right, left])
    assert [f.text for f in ordered] == ["Left col", "Right col", "Next line"]


def test_strip_running_headers_removes_kvb_headers_and_page_numbers() -> None:
    doc = pymupdf.open(FIXTURE_KVB)
    try:
        pages = [extract_native_fragments(page) for page in doc]
    finally:
        doc.close()

    # Before stripping, both running markers exist in the extracted fragments.
    raw_full = join_text(f for p in pages for f in p)
    assert "Classification | PUBLIC" in raw_full
    assert "Page 5 of 25" in raw_full

    cleaned_pages = strip_running_headers(pages)
    full_text = join_text(f for p in cleaned_pages for f in p)

    assert full_text.count("Classification | PUBLIC") == 0
    assert full_text.count("Page 5 of 25") == 0
    assert full_text.count("Page 1 of 25") == 0
    assert full_text.count("Page 25 of 25") == 0
    assert "pre-payment" in full_text
    assert "Annexure" in full_text


def test_strip_running_headers_preserves_single_page_documents() -> None:
    single = [
        [
            _frag("Classification | PUBLIC", page=1, block_index=0),
            _frag("Body text", page=1, block_index=1),
        ]
    ]
    assert strip_running_headers(single) == single


def test_join_text_and_normalise_for_match_are_strict_whitespace_only() -> None:
    frags = [
        _frag("  First\nclause  ", block_index=0),
        _frag("   ", block_index=1),
        _frag("pre-payment\tcharges.", block_index=2),
    ]
    joined = join_text(frags)
    assert joined == "First\nclause pre-payment\tcharges."

    norm = normalise_for_match(joined)
    assert norm == "First clause pre-payment charges."

    # Round-trip exact quote with different whitespace matches.
    quote = "First   clause\npre-payment  charges."
    assert normalise_for_match(quote) in norm

    # Case folding, punctuation stripping, or dash folding MUST NOT match.
    assert normalise_for_match("first clause pre-payment charges.") not in norm
    assert normalise_for_match("First clause prepayment charges.") not in norm
    assert normalise_for_match("First, clause pre-payment charges.") not in norm
    assert normalise_for_match("First clause pre–payment charges.") not in norm


def test_strip_running_headers_preserves_page1_body_and_short_docs() -> None:
    title = "Reserve Bank of India (Urban Co-operative Banks - Credit Facilities) 2026"
    # 5-page doc where title sits in the body of page 1 (y=180..198), and repeats in
    # the top margin (y=20..32) of pages 2..5. Page 1's body occurrence must NOT be stripped.
    pages = [
        [_frag(title, page=1, bbox=(50.0, 180.0, 500.0, 198.0), block_index=0)],
        *[
            [_frag(title, page=p, bbox=(50.0, 20.0, 500.0, 32.0), block_index=0)]
            for p in range(2, 6)
        ],
    ]
    cleaned = strip_running_headers(pages, page_heights=[792.0] * 5)
    assert [f.text for f in cleaned[0]] == [title]
    for p_idx in range(1, 5):
        assert cleaned[p_idx] == []

    # Without a min_pages guard (Fix D), margin lines repeating across all 3 pages are stripped.
    short = [
        [_frag(title, page=1, bbox=(50.0, 20.0, 500.0, 32.0), block_index=0)],
        [_frag(title, page=2, bbox=(50.0, 20.0, 500.0, 32.0), block_index=0)],
        [_frag(title, page=3, bbox=(50.0, 20.0, 500.0, 32.0), block_index=0)],
    ]
    assert strip_running_headers(short, page_heights=[792.0] * 3) == [[], [], []]


def test_strip_running_headers_never_strips_table_digits() -> None:
    # 5-page doc with footer page numbers ("1".."5") in bottom margin AND a table containing "1".
    pages = []
    for p in range(1, 6):
        frags = [
            _frag("1", page=p, bbox=(90.0, 750.0, 100.0, 764.0), block_index=0),
            _frag(str(p), page=p, bbox=(290.0, 775.0, 305.0, 788.0), block_index=1),
        ]
        pages.append(frags)

    table_boxes = {p: [(60.0, 735.0, 520.0, 770.0)] for p in range(1, 6)}
    cleaned = strip_running_headers(pages, page_heights=[792.0] * 5, table_bboxes=table_boxes)
    for p in range(5):
        kept_texts = [f.text for f in cleaned[p]]
        assert kept_texts == ["1"]


def test_strip_running_headers_strips_pages2_3_on_3page_doc_keeping_page1_title() -> None:
    hdr = "Reserve Bank of India (Urban Co-operative Banks - Credit Facilities) -"
    sub = "Amendment Directions, 2026"
    pages = [
        [
            _frag(hdr, page=1, bbox=(70.0, 198.0, 500.0, 215.0), block_index=0),
            _frag(sub, page=1, bbox=(70.0, 219.0, 300.0, 236.0), block_index=1),
            _frag("Paragraph 1 body.", page=1, bbox=(70.0, 270.0, 400.0, 290.0), block_index=2),
        ],
        [
            _frag(hdr, page=2, bbox=(70.0, 60.1, 500.0, 68.2), block_index=0),
            _frag(sub, page=2, bbox=(70.0, 67.1, 300.0, 75.2), block_index=1),
            _frag("Paragraph 2 body.", page=2, bbox=(70.0, 100.0, 400.0, 120.0), block_index=2),
            _frag("2", page=2, bbox=(290.0, 777.0, 305.0, 793.2), block_index=3),
        ],
        [
            _frag(hdr, page=3, bbox=(70.0, 60.1, 500.0, 68.2), block_index=0),
            _frag(sub, page=3, bbox=(70.0, 67.1, 300.0, 75.2), block_index=1),
            _frag("Paragraph 3 body.", page=3, bbox=(70.0, 100.0, 400.0, 120.0), block_index=2),
            _frag("3", page=3, bbox=(290.0, 777.0, 305.0, 793.2), block_index=3),
        ],
    ]
    cleaned = strip_running_headers(pages, page_heights=[841.9] * 3)
    assert [f.text for f in cleaned[0]] == [hdr, sub, "Paragraph 1 body."]
    assert [f.text for f in cleaned[1]] == ["Paragraph 2 body."]
    assert [f.text for f in cleaned[2]] == ["Paragraph 3 body."]
