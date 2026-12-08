from pathlib import Path

import numpy as np
import pymupdf
import pytest

from src.contracts.enums import DocType
from src.docintel.api import process_document
from src.docintel.ocr.base import OcrResult, assemble_ocr_table
from src.docintel.ocr.cascade import OcrCascade, quality_gate
from src.docintel.ocr.lexical import (
    check_char_shape_heuristics,
    check_closed_set_column,
    check_column_consistency,
    validate_ocr_lexically,
)


class _LexStubEngine:
    def __init__(self, name: str, results: list[OcrResult]) -> None:
        self.name = name
        self._results = results

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        return list(self._results)


def test_b1_closed_set_column_flags_invalid_state() -> None:
    states = [
        "Maharashtra",
        "Gujarat",
        "Haryana",
        "Punjab",
        "Karnataka",
        "Tamil Nadu",
        "Kerala",
        "Odisha",
        "West Bengal",
        "Puniab",
    ]
    vocab_name, hits, total, rate, flagged = check_closed_set_column(states)
    assert vocab_name == "indian_states_and_uts"
    assert hits == 9
    assert total == 10
    assert rate == pytest.approx(0.90)
    assert len(flagged) == 1
    assert flagged[0][0] == 9
    assert "Puniab" in flagged[0][1]
    assert states[9] == "Puniab"


def test_b2_column_consistency_flags_singleton_typo() -> None:
    sectors = ["Foundry", "Foundry", "Foundry", "Foundry", "Foundrv"]
    flagged = check_column_consistency(sectors)
    assert len(flagged) == 1
    assert flagged[0][0] == 4
    assert "Foundrv" in flagged[0][1]
    assert sectors[4] == "Foundrv"


def test_b3_char_shape_heuristics_flags_pipe_zero_one_rn_and_never_mutates() -> None:
    pipe_val = "Stee|"
    pipe_warns = check_char_shape_heuristics(pipe_val)
    assert any("B3:char_shape(|)" in w for w in pipe_warns)
    assert pipe_val == "Stee|"

    zero_warns = check_char_shape_heuristics("P0licy")
    assert any("B3:char_shape(0)" in w for w in zero_warns)

    one_warns = check_char_shape_heuristics("Punj1b")
    assert any("B3:char_shape(1)" in w for w in one_warns)

    rn_warns = check_char_shape_heuristics("rnicro sector")
    assert any("B3:char_shape(rn)" in w for w in rn_warns)

    # Genuine ampersand without space must remain clean and unflagged.
    amp_val = "Mandi Gobindgarh& Ludhiana"
    assert check_char_shape_heuristics(amp_val) == []
    assert amp_val == "Mandi Gobindgarh& Ludhiana"


def test_lexical_findings_preserve_confidence_and_set_lexical_doubt_without_failing_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows_data = [
        ["Sr", "Sector", "State", "Cluster"],
        ["1", "Foundry", "Maharashtra", "Kolhapur"],
        ["2", "Foundry", "Gujarat", "Rajkot"],
        ["3", "Foundry", "Haryana", "Faridabad"],
        ["4", "Foundry", "Punjab", "Batala"],
        ["5", "Foundrv", "Puniab", "Mandi Gobindgarh& Ludhiana"],
    ]
    cells: list[OcrResult] = []
    for r_i, row in enumerate(rows_data):
        for c_i, val in enumerate(row):
            cells.append(
                OcrResult(
                    text=val,
                    bbox=(
                        20.0 + c_i * 110.0,
                        40.0 + r_i * 22.0,
                        120.0 + c_i * 110.0,
                        56.0 + r_i * 22.0,
                    ),
                    confidence=0.96,
                )
            )

    # Gate must pass despite high-confidence lexical errors (not gate failures).
    gate = quality_gate(cells)
    assert gate.passed is True

    tbl = assemble_ocr_table(cells)
    updates, report = validate_ocr_lexically(cells, table=tbl)
    assert len(updates) == 2
    assert len(report.findings) == 2
    assert [c.text for c in cells] == [v for row in rows_data for v in row]

    # Verify unmodified confidence, lexical_doubt signal, and DocumentRecord.warnings in pipeline.
    pdf_path = tmp_path / "lex_table.pdf"
    doc = pymupdf.open()
    pg = doc.new_page(width=500, height=500)
    for i in range(16):
        pg.draw_line((20, 20 + i * 10), (400, 20 + i * 10), width=1.0)
    doc.save(pdf_path)
    doc.close()

    cascade = OcrCascade(
        primary=_LexStubEngine("rapidocr", cells),
        fallback=_LexStubEngine("doctr", []),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    rec, reg = process_document(str(pdf_path), DocType.POLICY)
    assert rec.failed_page_count == 0
    assert any("Foundrv" in w for w in rec.warnings)
    assert any("Puniab" in w for w in rec.warnings)

    all_frags = [f for c in reg.clauses for f in c.fragments]
    frag_puniab = next(f for f in all_frags if f.text == "Puniab")
    frag_amp = next(f for f in all_frags if f.text == "Mandi Gobindgarh& Ludhiana")
    assert frag_puniab.text == "Puniab"
    assert frag_puniab.confidence == pytest.approx(0.96)
    assert frag_puniab.low_confidence is False
    assert frag_puniab.lexical_doubt is True
    assert frag_puniab.groundable is False
    assert any("B1:closed_set" in w for w in frag_puniab.warnings)
    assert frag_amp.warnings == ()
    assert frag_amp.groundable is True
    assert frag_amp.confidence == pytest.approx(0.96)


def test_fix_i_preserves_engine_confidence_and_records_separate_lexical_doubt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows_data = [
        ["Sr", "Sector", "State", "Cluster"],
        ["1", "Foundry", "Maharashtra", "Kolhapur"],
        ["2", "Foundry", "Gujarat", "Rajkot"],
        ["3", "Foundry", "Haryana", "Faridabad"],
        ["4", "Foundry", "Punjab", "Batala"],
        ["5", "Foundrv", "Puniab", "Mandi Gobindgarh& Ludhiana"],
    ]
    cells = [
        OcrResult(
            text=val,
            bbox=(
                20.0 + c_i * 110.0,
                40.0 + r_i * 22.0,
                120.0 + c_i * 110.0,
                56.0 + r_i * 22.0,
            ),
            confidence=0.9958 if val == "Puniab" else 0.96,
        )
        for r_i, row in enumerate(rows_data)
        for c_i, val in enumerate(row)
    ]
    pdf_path = tmp_path / "lex_fix_i.pdf"
    doc = pymupdf.open()
    pg = doc.new_page(width=500, height=500)
    for i in range(16):
        pg.draw_line((20, 20 + i * 10), (400, 20 + i * 10), width=1.0)
    doc.save(pdf_path)
    doc.close()

    cascade = OcrCascade(
        primary=_LexStubEngine("rapidocr", cells),
        fallback=_LexStubEngine("doctr", []),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    _, reg = process_document(str(pdf_path), DocType.POLICY)
    all_frags = [f for c in reg.clauses for f in c.fragments]
    frag_puniab = next(f for f in all_frags if f.text == "Puniab")
    frag_foundrv = next(f for f in all_frags if f.text == "Foundrv")
    frag_amp = next(f for f in all_frags if f.text == "Mandi Gobindgarh& Ludhiana")

    # Engine confidence is NEVER overwritten; lexical doubt travels as its own signal.
    assert frag_puniab.confidence == pytest.approx(0.9958)
    assert frag_puniab.low_confidence is False
    assert frag_puniab.lexical_doubt is True
    assert frag_puniab.lexical_checks == ("B1",)
    assert frag_puniab.groundable is False

    assert frag_foundrv.confidence == pytest.approx(0.96)
    assert frag_foundrv.lexical_doubt is True
    assert frag_foundrv.lexical_checks == ("B2",)
    assert frag_foundrv.groundable is False

    assert frag_amp.lexical_doubt is False
    assert frag_amp.lexical_checks == ()
    assert frag_amp.groundable is True
    assert reg.find_quote("Puniab") == []
    assert len(reg.find_quote("Mandi Gobindgarh& Ludhiana")) == 1
