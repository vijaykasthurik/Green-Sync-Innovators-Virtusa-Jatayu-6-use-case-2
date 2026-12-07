import json
from datetime import date
from pathlib import Path

import pymupdf

from src.audit.c6 import AuditLog
from src.checks.c5_diff import Difference, DiffReport
from src.contracts.obligation import Obligation
from src.report.findings import (
    assemble_findings,
    record_decision_1,
    record_decision_2,
    render_highlighted_page,
    submit_correction,
)
from tests.fixtures import load_registry


def test_pdf_highlight_renders_png_at_bbox(tmp_path: Path) -> None:
    pdf_path = tmp_path / "sample.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 150), "Banks shall not levy any pre-payment charges.")
    doc.save(str(pdf_path))
    doc.close()

    png_bytes = render_highlighted_page(pdf_path, 1, (70.0, 135.0, 400.0, 165.0))
    assert png_bytes.startswith(b"\x89PNG")
    assert len(png_bytes) > 500


def test_two_separate_decisions_and_correction_gold_set(tmp_path: Path) -> None:
    reg = load_registry("rbi_prepayment_charges_synthetic")
    ob1 = Obligation(
        obligation_id="ob-1",
        document_id=reg.document_id,
        clause_id=reg.clauses[0].clause_id,
        quote=reg.clauses[0].text,
        subject="MSE floating rate term loans",
        action="prohibit",
        effective_date=date(2026, 6, 15),
    )
    ob2 = Obligation(
        obligation_id="ob-2",
        document_id=reg.document_id,
        clause_id=reg.clauses[1].clause_id,
        quote=reg.clauses[1].text,
        subject="Bank website disclosure",
        action="disclose",
    )
    drift_diff = DiffReport(
        policy_vs_rule=[
            Difference(
                field="threshold",
                left={"value": 5000000, "unit": "INR", "comparator": "<="},
                right={"value": 2000000, "unit": "INR", "comparator": "<="},
                kind="threshold_moved",
            )
        ]
    )
    findings = assemble_findings(
        [
            {"obligation": ob2, "diff": DiffReport()},
            {"obligation": ob1, "diff": drift_diff},
        ],
        reg,
    )
    # Highest risk (with drift) sorted first
    assert findings[0].obligation.obligation_id == "ob-1"
    assert findings[0].is_drift is True

    audit = AuditLog(db_path=tmp_path / "audit.db")
    record_decision_1(
        findings[0], accepted=True, actor="human:compliance", audit_log=audit, trace_id="tr-b9"
    )
    record_decision_2(
        findings[0], authorised=False, actor="human:compliance", audit_log=audit, trace_id="tr-b9"
    )

    events = audit.list_events("tr-b9")
    assert len(events) == 2
    assert events[0]["action"] == "gate1_decision_1_accept_findings"
    assert events[1]["action"] == "gate1_decision_2_authorise_phase2"
    assert events[1]["outcome"] == "not_authorised"

    gold_file = tmp_path / "gold.jsonl"
    new_ob = submit_correction(
        findings[0],
        wrong_component="layer3_extraction",
        corrected_fields={"subject": "MSEs up to 50 lakh"},
        actor="human:compliance",
        audit_log=audit,
        trace_id="tr-b9",
        gold_path=gold_file,
    )
    assert new_ob.version == 2
    lines = gold_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["wrong_component"] == "layer3_extraction"
    assert entry["obligation"]["version"] == 2
    assert audit.verify_chain() is True
    audit.close()
