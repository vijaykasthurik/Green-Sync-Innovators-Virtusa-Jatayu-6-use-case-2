from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from scripts.susai_inspector import _render_page_fragments_html
from src.contracts.enums import PageBucket, SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.events import STAGE_ORDER, PipelineEvent
from src.docintel.inspector import (
    InspectionResult,
    assemble_document_extracted_text,
    assemble_page_extracted_text,
    build_page_overlay_svg,
    format_cli_summary,
    format_fragment_metadata,
    inspect_document,
)

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


def test_stage_order_matches_pipeline_spec() -> None:
    assert STAGE_ORDER == (
        "load",
        "measure",
        "route",
        "preprocess",
        "ocr",
        "merge",
        "strip_headers",
        "segment",
        "pack",
    )


def test_inspect_document_emits_real_ordered_events_on_scanned_sample() -> None:
    events: list[PipelineEvent] = []
    result = inspect_document(FIXTURE_SCANNED, on_event=events.append)

    assert isinstance(result, InspectionResult)
    assert result.page_count == 1
    assert result.is_scanned_doc is True
    assert result.decisions[0].bucket is PageBucket.OCR_NEEDED

    stages_seen = [e.stage for e in events]
    assert "load" in stages_seen
    assert "measure" in stages_seen
    assert "route" in stages_seen
    # Never emits unknown stages or out-of-order stage jumps for executed stages.
    executed_indices = [STAGE_ORDER.index(s) for s in stages_seen]
    assert executed_indices == sorted(executed_indices)
    assert all(e.timestamp.tzinfo is not None for e in events)


def test_inspect_document_kvb_captures_signals_decisions_and_overlay() -> None:
    events: list[PipelineEvent] = []
    result = inspect_document(FIXTURE_KVB, on_event=events.append)

    assert result.page_count == 25
    assert result.is_scanned_doc is False
    assert len(result.signals) == 25
    assert len(result.decisions) == 25

    measure_completed = [e for e in events if e.stage == "measure" and e.status == "completed"]
    route_completed = [e for e in events if e.stage == "route" and e.status == "completed"]
    assert len(measure_completed) == 25
    assert len(route_completed) == 25
    assert [e.page for e in route_completed] == list(range(1, 26))

    # Page 1 has native fragments; page 25 has native header + 1 scheduled OCR region.
    p1_frags = result.page_fragments[1]
    assert len(p1_frags) > 0
    assert all(f.source is SourceKind.NATIVE for f in p1_frags)

    p25_decision = result.decisions[24]
    assert p25_decision.bucket is PageBucket.OCR_NEEDED
    assert len(p25_decision.ocr_regions) == 1
    assert any(f.source is SourceKind.OCR for f in result.page_fragments[25])
    assert len(result.ocr_traces[25]) == 1
    assert result.ocr_traces[25][0].gate_passed is False
    assert any(not f.groundable for f in result.page_fragments[25])
    assert any(f.low_confidence for f in result.page_fragments[25])
    assert any(f.lexical_doubt for f in result.page_fragments[25])
    assert result.ocr_traces[25][0].table_rows is not None
    assert len(result.ocr_traces[25][0].table_rows) == 61

    svg = build_page_overlay_svg(
        width=612.0,
        height=792.0,
        fragments=result.page_fragments[25],
        ocr_regions=p25_decision.ocr_regions,
    )
    assert "<svg" in svg
    assert "ocr-region" in svg
    assert "fragment-native" in svg
    assert "fragment-ocr" in svg

    summary = format_cli_summary(result)
    assert "25 pages" in summary
    assert "page 25" in summary.lower() or "p25" in summary.lower()


def test_inspect_missing_file_raises_and_emits_failure() -> None:
    events: list[PipelineEvent] = []
    with pytest.raises(FileNotFoundError):
        inspect_document(
            Path("tests/fixtures/track_a/pdfs/does_not_exist.pdf"),
            on_event=events.append,
        )

    assert any(e.stage == "load" and e.status == "failed" for e in events)


def test_extracted_text_helpers_preserve_reading_order_and_provenance() -> None:
    long_native = "First native line " + ("X" * 260)
    frags = [
        TextFragment(
            text=long_native,
            page=3,
            bbox=(10.0, 20.0, 300.0, 40.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=0,
        ),
        TextFragment(
            text="1\tBrass\tHaryana\tJagadhari",
            page=3,
            bbox=(12.0, 50.0, 480.0, 190.0),
            source=SourceKind.OCR,
            confidence=0.94,
            ocr_engine="rapidocr",
            block_index=1,
        ),
        TextFragment(
            text="Trailing native footnote",
            page=3,
            bbox=(10.0, 210.0, 250.0, 230.0),
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=2,
        ),
    ]

    raw = assemble_page_extracted_text(frags, include_metadata=False)
    assert long_native in raw
    assert raw.index(long_native) < raw.index("1\tBrass\tHaryana") < raw.index("Trailing native")

    annotated = assemble_page_extracted_text(frags, include_metadata=True)
    assert "page 3 | NATIVE | conf=1.00 | bbox=(10.0, 20.0, 300.0, 40.0)" in annotated
    assert "page 3 | OCR (rapidocr) | conf=0.94 | bbox=(12.0, 50.0, 480.0, 190.0)" in annotated
    assert format_fragment_metadata(frags[1], 1).startswith("#2 | page 3 | OCR (rapidocr)")

    doc_text = assemble_document_extracted_text({1: [], 3: frags}, page_count=3)
    assert "=== Page 1 (0 fragment(s)) ===\n(no extracted text)" in doc_text
    assert "=== Page 3 (3 fragment(s)) ===" in doc_text

    html = _render_page_fragments_html(3, frags, PageBucket.OCR_NEEDED)
    assert "frag-card-native" in html and "frag-card-ocr" in html
    assert "src-badge-native" in html and "src-badge-ocr" in html
    assert long_native in html
    assert html.index(long_native) < html.index("1\tBrass\tHaryana") < html.index("Trailing native")
    assert "Page 3" in html
    assert "Confidence: 0.94" in html
    assert "BBox: (12.0, 50.0, 480.0, 190.0)" in html


def test_streamlit_extracted_text_tab_digital_and_scanned_pdfs() -> None:
    app_script = Path(__file__).resolve().parents[2] / "scripts" / "susai_inspector.py"
    at = AppTest.from_file(app_script, default_timeout=240)
    at.run()
    assert not at.exception, at.exception

    tab_labels = [t.label for t in at.tabs]
    assert tab_labels == [
        "OCR Cascade Trace",
        "Clause Tree",
        "PipelineEvent Stream",
        "Extracted Text",
    ]

    # Default KVB run starts on page 25 (mixed native header + OCR table).
    inspection = at.session_state["inspection"]
    assert inspection.page_count == 25
    assert int(at.session_state["selected_page"]) == 25
    code_texts = [c.value for c in at.code]
    p25_expected = assemble_page_extracted_text(inspection.page_fragments[25])
    assert any(p25_expected in val for val in code_texts)
    rendered_html = "\n".join(m.value for m in at.markdown)
    assert "frag-card-ocr" in rendered_html
    assert "Confidence:" in rendered_html
    assert "BBox:" in rendered_html
    assert "Page 25" in rendered_html

    # Select page 1 (born-digital page) via page selector inside Extracted Text tab.
    at.selectbox(key="extracted_text_page").select(1).run()
    assert not at.exception, at.exception
    assert int(at.session_state["selected_page"]) == 1
    p1_expected = assemble_page_extracted_text(inspection.page_fragments[1])
    assert p1_expected
    assert any(p1_expected in c.value for c in at.code)
    p1_html = "\n".join(m.value for m in at.markdown)
    assert "frag-card-native" in p1_html
    assert "Confidence: 1.00" in p1_html
    assert "Page 1" in p1_html

    # Toggle scope to "All pages" and provenance tags for copy output.
    at.checkbox(key="extracted_text_with_meta").set_value(True).run()
    at.radio(key="extracted_text_scope").set_value("All pages").run()
    assert not at.exception, at.exception
    all_code = "\n".join(c.value for c in at.code)
    assert "=== Page 1 (" in all_code
    assert "=== Page 25 (" in all_code
    expected_ocr_engine = next(
        (f.ocr_engine for f in inspection.page_fragments[25] if f.ocr_engine),
        None,
    )
    assert expected_ocr_engine in ("ocria-nano", "rapidocr")
    assert f"OCR ({expected_ocr_engine})" in all_code
    assert "NATIVE | conf=1.00" in all_code

    # Switch document to scanned_sample.pdf (100% scanned OCR PDF) and verify Extracted Text tab.
    doc_options = at.selectbox[0].options
    scanned_opt = next(opt for opt in doc_options if "scanned_sample.pdf" in opt)
    at.checkbox(key="extracted_text_with_meta").set_value(False).run()
    at.radio(key="extracted_text_scope").set_value("Selected page").run()
    at.selectbox[0].select(scanned_opt).run()
    assert not at.exception, at.exception

    scan_insp = at.session_state["inspection"]
    assert scan_insp.is_scanned_doc is True
    scan_expected = assemble_page_extracted_text(scan_insp.page_fragments[1])
    assert scan_expected
    assert any(scan_expected in c.value for c in at.code)
    scan_html = "\n".join(m.value for m in at.markdown)
    assert "frag-card-ocr" in scan_html
    assert "Source: ocr" in scan_html
    assert "BBox:" in scan_html
