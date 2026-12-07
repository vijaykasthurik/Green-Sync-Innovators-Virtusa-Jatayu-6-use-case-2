from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.audit.c6 import AuditLog
from src.report.demo_workflow import run_sample_circular
from src.report.findings import render_highlighted_page


def test_sample_circular_workflow_e2e_and_repeat_idempotency(tmp_path: Path) -> None:
    audit = AuditLog(db_path=tmp_path / "demo_audit.db")
    pdf_path = tmp_path / "demo.pdf"

    r1 = run_sample_circular(audit, pdf_path=pdf_path, cache_dir=tmp_path / "cache")
    r2 = run_sample_circular(audit, pdf_path=pdf_path, cache_dir=tmp_path / "cache")

    assert r1.trace_id != r2.trace_id
    assert len(r1.findings) == 2
    assert len(r2.findings) == 2  # repeated runs do not duplicate findings
    assert r1.findings[0].is_drift is True
    assert r1.findings[0].risk_score >= r1.findings[1].risk_score
    assert r1.c3_agree is True
    assert r1.audit_verified is True

    events = audit.list_events(r1.trace_id)
    actors = {e["actor"] for e in events}
    assert {"TrackB-Demo", "A1", "C1", "A2", "C3", "C4", "C5", "A6", "Layer6"}.issubset(actors)

    # Synthetic PDF highlight works at exact bbox
    f0 = r1.findings[0]
    assert f0.page == 1 and f0.bbox is not None
    png = render_highlighted_page(pdf_path, f0.page, f0.bbox)
    assert png.startswith(b"\x89PNG")
    assert audit.verify_chain() is True
    audit.close()


def test_streamlit_run_sample_circular_and_gate1_decisions(tmp_path: Path, monkeypatch) -> None:
    from config.settings import settings

    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'ui_demo.db'}")

    app_path = Path(__file__).resolve().parents[2] / "src" / "ui" / "app.py"
    at = AppTest.from_file(app_path).run(timeout=30)
    assert not at.exception

    # Click "Run Sample Circular"
    run_btn = next(b for b in at.button if b.label == "Run Sample Circular")
    run_btn.click().run(timeout=45)
    assert not at.exception

    # Findings + DRIFT + Live Console populated
    assert any("Policy vs Rule DRIFT" in m.value for m in at.markdown)
    assert len(at.code) >= 2

    # Click Decision 1 and Decision 2 separately
    d1_btn = next(b for b in at.button if "Decision 1" in b.label)
    d1_btn.click().run(timeout=45)
    assert not at.exception
    assert any("Decision 1 recorded: accepted" in s.value for s in at.success)

    d2_btn = next(b for b in at.button if "Decision 2" in b.label)
    d2_btn.click().run(timeout=45)
    assert not at.exception
    assert any("Decision 2 recorded: authorised" in s.value for s in at.success)
