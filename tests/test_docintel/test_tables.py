from dataclasses import dataclass
from pathlib import Path

import pymupdf
import pytest

from src.contracts.enums import DocType
from src.docintel.api import run_layer2_pipeline
from src.docintel.tables import (
    ExtractedTable,
    clean_pymupdf_table,
    merge_cross_page_tables,
)

_PDF_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "track_a" / "pdfs"


@dataclass
class _StubRow:
    cells: list[tuple[float, float, float, float] | None]


class _StubTable:
    def __init__(
        self,
        bbox: tuple[float, float, float, float],
        rows_text: list[list[str | None]],
        rows_boxes: list[list[tuple[float, float, float, float] | None]] | None = None,
    ) -> None:
        self.bbox = bbox
        self._text = rows_text
        self.rows = [_StubRow(r) for r in rows_boxes] if rows_boxes is not None else []

    def extract(self) -> list[list[str | None]]:
        return self._text


def test_two_col_table_never_exceeds_two_columns_even_with_spacers() -> None:
    stub = _StubTable(
        bbox=(90.0, 130.0, 500.0, 220.0),
        rows_text=[
            ["", "Category", "", "Limit", ""],
            ["Tier 1", None, "₹5 lakh", None, None],
            ["Tier 2", None, "₹7.5 lakh", None, None],
            ["Tier 3 & 4", None, "₹10 lakh", None, None],
        ],
        rows_boxes=[
            [
                (90.0, 130.0, 95.0, 150.0),
                (95.0, 130.0, 210.0, 150.0),
                (210.0, 130.0, 215.0, 150.0),
                (215.0, 130.0, 495.0, 150.0),
                (495.0, 130.0, 500.0, 150.0),
            ],
            [(90.0, 150.0, 212.0, 173.0), None, (212.0, 150.0, 500.0, 173.0), None, None],
            [(90.0, 173.0, 212.0, 196.0), None, (212.0, 173.0, 500.0, 196.0), None, None],
            [(90.0, 196.0, 212.0, 220.0), None, (212.0, 196.0, 500.0, 220.0), None, None],
        ],
    )
    cleaned = clean_pymupdf_table(stub, page=3, page_height=841.9)
    assert cleaned is not None
    assert cleaned.raw_cols == 5
    assert cleaned.cols == 2
    assert cleaned.header_row == ["Category", "Limit"]
    # Currency/limit rows must remain data rows and never fold into headers.
    assert cleaned.rows == [
        ["Tier 1", "₹5 lakh"],
        ["Tier 2", "₹7.5 lakh"],
        ["Tier 3 & 4", "₹10 lakh"],
    ]


def test_spacer_table_collapses_to_three_aligned_columns() -> None:
    # Mimics KVB p2 TOC geometry: 9 raw cols with 5.4pt empty spacers in r0..r1 and 3-col data rows.
    stub = _StubTable(
        bbox=(72.3, 79.6, 539.8, 160.0),
        rows_text=[
            ["", "S.No", "", "", "Particulars", "", "", "Pg.No.", ""],
            ["", "", "", "", "Part A – MSME Credit", "", "", "", ""],
            ["1", None, None, "Introduction", None, None, "3", None, None],
            ["2", None, None, "Credit Guarantee Schemes", None, None, "3", None, None],
        ],
        rows_boxes=[
            [
                (72.3, 79.6, 77.7, 93.4),
                (77.7, 79.6, 106.3, 93.4),
                (106.3, 79.6, 111.7, 93.4),
                (111.7, 79.6, 117.1, 93.4),
                (117.1, 79.6, 483.0, 93.4),
                (483.0, 79.6, 488.4, 93.4),
                (488.4, 79.6, 493.8, 93.4),
                (493.8, 79.6, 534.5, 93.4),
                (534.5, 79.6, 539.8, 93.4),
            ],
            [
                (72.3, 93.4, 77.7, 107.0),
                (77.7, 93.4, 106.3, 107.0),
                (106.3, 93.4, 111.7, 107.0),
                (111.7, 93.4, 117.1, 107.0),
                (117.1, 93.4, 483.0, 107.0),
                (483.0, 93.4, 488.4, 107.0),
                (488.4, 93.4, 493.8, 107.0),
                (493.8, 93.4, 534.5, 107.0),
                (534.5, 93.4, 539.8, 107.0),
            ],
            [
                (72.3, 107.0, 111.7, 120.8),
                None,
                None,
                (111.7, 107.0, 488.4, 120.8),
                None,
                None,
                (488.4, 107.0, 539.8, 120.8),
                None,
                None,
            ],
            [
                (72.3, 120.8, 111.7, 134.6),
                None,
                None,
                (111.7, 120.8, 488.4, 134.6),
                None,
                None,
                (488.4, 120.8, 539.8, 134.6),
                None,
                None,
            ],
        ],
    )
    cleaned = clean_pymupdf_table(stub, page=2, page_height=792.0)
    assert cleaned is not None
    assert cleaned.cols == 3
    assert cleaned.header_row == ["S.No", "Particulars", "Pg.No."]
    assert cleaned.rows == [
        ["", "Part A – MSME Credit", ""],
        ["1", "Introduction", "3"],
        ["2", "Credit Guarantee Schemes", "3"],
    ]


def test_merged_header_folds_subheader_and_drops_column_index_banner() -> None:
    # 1. Merged multi-column header folds subheader row labels cleanly.
    merged_hdr = _StubTable(
        bbox=(76.9, 352.2, 532.8, 428.2),
        rows_text=[
            ["S.No", "Certification Level", "Concession from Applicable Rate", None],
            [None, None, "ROI %", "Processing Fee"],
            ["1", "Level 1: Bronze", "0.20%", "0.10"],
            ["2", "Level 2: Silver", "0.30%", "0.20"],
        ],
        rows_boxes=[
            [
                (76.9, 352.2, 119.1, 370.0),
                (119.1, 352.2, 284.7, 370.0),
                (284.7, 352.2, 532.8, 370.0),
                None,
            ],
            [
                (76.9, 370.0, 119.1, 388.0),
                (119.1, 370.0, 284.7, 388.0),
                (284.7, 370.0, 408.0, 388.0),
                (408.0, 370.0, 532.8, 388.0),
            ],
            [
                (76.9, 388.0, 119.1, 408.0),
                (119.1, 388.0, 284.7, 408.0),
                (284.7, 388.0, 408.0, 408.0),
                (408.0, 388.0, 532.8, 408.0),
            ],
            [
                (76.9, 408.0, 119.1, 428.2),
                (119.1, 408.0, 284.7, 428.2),
                (284.7, 408.0, 408.0, 428.2),
                (408.0, 408.0, 532.8, 428.2),
            ],
        ],
    )
    cleaned_sub = clean_pymupdf_table(merged_hdr, page=24, page_height=792.0)
    assert cleaned_sub is not None
    assert cleaned_sub.cols == 4
    assert cleaned_sub.header_row == [
        "S.No",
        "Certification Level",
        "Concession from Applicable Rate / ROI %",
        "Concession from Applicable Rate / Processing Fee",
    ]
    assert cleaned_sub.rows == [
        ["1", "Level 1: Bronze", "0.20%", "0.10"],
        ["2", "Level 2: Silver", "0.30%", "0.20"],
    ]

    # 2. Sequential column-numbering banner row ['1', '2', '3'] is consumed without becoming data.
    numbered_stub = _StubTable(
        bbox=(66.6, 147.5, 555.6, 260.0),
        rows_text=[
            ["Sr. No.", "District", "Lead Bank"],
            ["1", "2", "3"],
            ["1", "Dharwad", "Canara Bank"],
            ["2", "Belagavi", "SBI"],
        ],
    )
    cleaned_num = clean_pymupdf_table(numbered_stub, page=13, page_height=841.9)
    assert cleaned_num is not None
    assert cleaned_num.header_row == ["Sr. No.", "District", "Lead Bank"]
    assert cleaned_num.rows == [
        ["1", "Dharwad", "Canara Bank"],
        ["2", "Belagavi", "SBI"],
    ]


def test_cross_page_merge_preserves_original_header_and_appends_continuation_rows() -> None:
    tbl_p10 = ExtractedTable(
        page=10,
        end_page=10,
        origin="native",
        raw_cols=3,
        cols=3,
        header_row=["Activity", "Fund based Working Capital Limit", "Method of assessment"],
        rows=[["MSE", "Up to Rs. 500 lakh", "Turnover Method"]],
        bbox=(72.2, 667.2, 539.9, 708.5),
        col_widths=[86.1, 239.8, 141.8],
    )
    tbl_p11_no_repeat = ExtractedTable(
        page=11,
        end_page=11,
        origin="native",
        raw_cols=3,
        cols=3,
        header_row=["", "Above Rs. 500 lakh", "MPBF Second Method"],
        rows=[
            ["Medium Enterprises & Traders", "Up to Rs. 200 lakh", "Turnover Method"],
            ["", "Above Rs. 500 lakh", "MPBF Second Method"],
        ],
        bbox=(72.2, 54.1, 539.9, 109.6),
        col_widths=[86.1, 239.8, 141.8],
    )
    tbl_p12_repeat = ExtractedTable(
        page=12,
        end_page=12,
        origin="native",
        raw_cols=3,
        cols=3,
        header_row=["Activity", "Fund based Working Capital Limit", "Method of assessment"],
        rows=[["Export", "Up to Rs. 100 lakh", "Simplified Method"]],
        bbox=(72.2, 54.1, 539.9, 95.0),
        col_widths=[86.1, 239.8, 141.8],
    )

    merged = merge_cross_page_tables(
        [tbl_p10, tbl_p11_no_repeat],
        page_heights={10: 792.0, 11: 792.0},
    )
    assert len(merged) == 1
    assert merged[0].page == 10
    assert merged[0].end_page == 11
    assert merged[0].header_row == [
        "Activity",
        "Fund based Working Capital Limit",
        "Method of assessment",
    ]
    assert merged[0].rows == [
        ["MSE", "Up to Rs. 500 lakh", "Turnover Method"],
        ["", "Above Rs. 500 lakh", "MPBF Second Method"],
        ["Medium Enterprises & Traders", "Up to Rs. 200 lakh", "Turnover Method"],
        ["", "Above Rs. 500 lakh", "MPBF Second Method"],
    ]

    # When continuation repeats the header on p12, drop duplicate header row cleanly.
    merged_repeat = merge_cross_page_tables(
        [
            ExtractedTable(
                page=11,
                end_page=11,
                origin="native",
                raw_cols=3,
                cols=3,
                header_row=tbl_p10.header_row,
                rows=tbl_p10.rows,
                bbox=(72.2, 667.2, 539.9, 708.5),
                col_widths=[86.1, 239.8, 141.8],
            ),
            tbl_p12_repeat,
        ],
        page_heights={11: 792.0, 12: 792.0},
    )
    assert len(merged_repeat) == 1
    assert merged_repeat[0].rows == [
        ["MSE", "Up to Rs. 500 lakh", "Turnover Method"],
        ["Export", "Up to Rs. 100 lakh", "Simplified Method"],
    ]


@pytest.mark.skipif(
    not (_PDF_DIR / "rbi_ucb_credit_facilities_2026.pdf").is_file(),
    reason="UCB fixture PDF not present",
)
def test_pipeline_exposes_clean_ucb_table() -> None:
    artifacts = run_layer2_pipeline(
        _PDF_DIR / "rbi_ucb_credit_facilities_2026.pdf",
        doc_type=DocType.CIRCULAR,
    )
    assert len(artifacts.tables) == 1
    tbl = artifacts.tables[0]
    assert tbl.cols == 2
    assert len(tbl.rows) == 3
    assert tbl.rows[1] == ["Tier 2", "₹7.5 lakh"]


def test_packed_list_cell_splits_equal_parts_and_notes_unequal_counts() -> None:
    equal_stub = _StubTable(
        bbox=(50.0, 100.0, 500.0, 220.0),
        rows_text=[
            ["Facility", "Time Frame"],
            [
                "i) Fresh sanction\nii) Renewal\niii) Enhancement\niv) Adhoc limit",
                "14 days\n7 days\n21 days\n3 days",
            ],
        ],
    )
    cleaned_eq = clean_pymupdf_table(equal_stub, page=5, page_height=792.0)
    assert cleaned_eq is not None
    assert cleaned_eq.notes == []
    assert cleaned_eq.rows == [
        ["i) Fresh sanction", "14 days"],
        ["ii) Renewal", "7 days"],
        ["iii) Enhancement", "21 days"],
        ["iv) Adhoc limit", "3 days"],
    ]

    unequal_stub = _StubTable(
        bbox=(50.0, 100.0, 500.0, 220.0),
        rows_text=[
            ["Facility", "Time Frame"],
            [
                "i) Fresh\na) Upto 25L\nb) Over 25L\nii) Renewal\niii) Adhoc",
                "14 days\n6 weeks\n2 weeks\n1 week",
            ],
        ],
    )
    cleaned_uneq = clean_pymupdf_table(unequal_stub, page=10, page_height=792.0)
    assert cleaned_uneq is not None
    assert len(cleaned_uneq.rows) == 1
    assert any(
        "differ" in note and "col 0=5" in note and "col 1=4" in note for note in cleaned_uneq.notes
    )

    wrapped_prose_stub = _StubTable(
        bbox=(50.0, 100.0, 550.0, 220.0),
        rows_text=[
            ["SI. No.", "Circular No.", "Subject"],
            ["1", "FIDD.CO.FSD.BC.No.08\n/05.05.010/2025-26", "Master Direction on\nMSME Sector"],
        ],
    )
    cleaned_wrap = clean_pymupdf_table(wrapped_prose_stub, page=15, page_height=792.0)
    assert cleaned_wrap is not None
    assert cleaned_wrap.notes == []
    assert cleaned_wrap.rows == [
        ["1", "FIDD.CO.FSD.BC.No.08 /05.05.010/2025-26", "Master Direction on MSME Sector"]
    ]


@pytest.mark.skipif(
    not (_PDF_DIR / "kvb_msme_policy.pdf").is_file(),
    reason="KVB fixture PDF not present",
)
def test_kvb_page_10_unequal_packed_cell_left_intact_and_noted() -> None:
    doc = pymupdf.open(_PDF_DIR / "kvb_msme_policy.pdf")
    try:
        page10 = doc[9]
        raw_tables = page10.find_tables().tables
        assert len(raw_tables) >= 1
        cleaned = clean_pymupdf_table(raw_tables[0], page=10, page_height=float(page10.rect.height))
    finally:
        doc.close()

    assert cleaned is not None
    assert cleaned.header_row == ["Facility", "Time Frame"]
    assert len(cleaned.rows) == 1
    assert any("col 0=5" in note and "col 1=4" in note for note in cleaned.notes)


def test_center_based_parent_assignment_beats_shifted_overlap_and_records_ambiguity() -> None:
    # Col 2 spans (90, 184) -> midpoint 137.0 sits inside Parent B (132, 145), even though
    # Parent A (40, 132) has larger overlap area with col 2 (42pt vs 13pt).
    stub = _StubTable(
        bbox=(40.0, 100.0, 184.0, 200.0),
        rows_text=[
            ["Parent A", None, "Parent B"],
            ["Sub A1", "Sub A2", "Sub B"],
            ["10", "20", "30"],
        ],
        rows_boxes=[
            [(40.0, 100.0, 132.0, 120.0), None, (132.0, 100.0, 145.0, 120.0)],
            [(40.0, 120.0, 65.0, 140.0), (65.0, 120.0, 90.0, 140.0), (90.0, 120.0, 184.0, 140.0)],
            [(40.0, 140.0, 65.0, 160.0), (65.0, 140.0, 90.0, 160.0), (90.0, 140.0, 184.0, 160.0)],
        ],
    )
    cleaned = clean_pymupdf_table(stub, page=3, page_height=792.0)
    assert cleaned is not None
    assert cleaned.header_row == ["Parent A / Sub A1", "Parent A / Sub A2", "Parent B / Sub B"]
    assert any(
        "Parent A" in amb and "Parent B" in amb and "5.0pt" in amb for amb in cleaned.ambiguities
    )


@pytest.mark.skipif(
    not (_PDF_DIR / "rbi_msme_master_direction_2026.pdf").is_file(),
    reason="MD fixture PDF not present",
)
def test_md_page_12_records_parent_header_ambiguities() -> None:
    doc = pymupdf.open(_PDF_DIR / "rbi_msme_master_direction_2026.pdf")
    try:
        page12 = doc[11]
        raw_tables = page12.find_tables().tables
        assert len(raw_tables) >= 1
        cleaned = clean_pymupdf_table(raw_tables[0], page=12, page_height=float(page12.rect.height))
    finally:
        doc.close()

    assert cleaned is not None
    assert cleaned.cols == 17
    assert "APPLICATI ONS" in cleaned.header_row[15]
    assert any("col 9:" in a and "Small Enterprises" in a for a in cleaned.ambiguities)
    assert any("col 13:" in a and "Total MSME" in a for a in cleaned.ambiguities)
    assert any("col 15:" in a and "NFB" in a and "5.1pt" in a for a in cleaned.ambiguities)
