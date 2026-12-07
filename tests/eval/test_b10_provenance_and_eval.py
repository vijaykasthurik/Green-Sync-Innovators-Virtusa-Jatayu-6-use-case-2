"""Tests for B10 real gold-set provenance workflow and detailed evaluation metrics."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from src.contracts.obligation import Obligation, ThresholdSpec
from tests.eval.provenance import (
    GoldProvenanceManifest,
    RealGoldRecord,
    approved_obligations_from_manifest,
    compute_file_sha256,
    load_provenance_manifest,
    record_human_review,
    save_provenance_manifest,
)
from tests.eval.run import evaluate_predictions_detailed


def _make_sample_manifest(tmp_path: Path) -> tuple[Path, Path, Path]:
    src_file = tmp_path / "sources" / "sample.html"
    src_file.parent.mkdir(parents=True, exist_ok=True)
    src_file.write_text("REs shall release documents within 30 days.", encoding="utf-8")
    sha = compute_file_sha256(src_file)

    rec = RealGoldRecord(
        obligation_id="real-test-01",
        document_id="RBI/2023-24/60",
        document_title="Test Circular",
        source_url="https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12535",
        source_file="sources/sample.html",
        source_sha256=sha,
        page_or_section="Para 2",
        clause_id="RBI-2023-24-60::para-2",
        quote="REs shall release documents within 30 days.",
        subject="Property documents",
        action="require",
        condition="after settlement",
        threshold=ThresholdSpec(value=30, unit="days", comparator="<="),
        exceptions=[],
    )
    manifest = GoldProvenanceManifest(
        dataset_name="test_real_gold",
        created_at_utc=datetime.now(UTC),
        sources=[{"document_id": "RBI/2023-24/60", "sha256": sha}],
        records=[rec],
    )
    m_path = tmp_path / "manifest.json"
    h_path = tmp_path / "history.jsonl"
    save_provenance_manifest(manifest, m_path)
    return m_path, h_path, src_file


def test_pending_and_rejected_records_never_count_as_approved(tmp_path: Path) -> None:
    m_path, h_path, _ = _make_sample_manifest(tmp_path)
    manifest = load_provenance_manifest(m_path)
    assert manifest.records[0].review_status == "pending"
    assert approved_obligations_from_manifest(manifest) == []

    # Empty reviewer must fail
    with pytest.raises(ValueError, match="Reviewer identity"):
        record_human_review(
            obligation_id="real-test-01",
            decision="approved",
            reviewer="   ",
            manifest_path=m_path,
            history_path=h_path,
            sources_root=tmp_path,
        )

    # Explicit rejection keeps record out of approved set and writes history
    rejected = record_human_review(
        obligation_id="real-test-01",
        decision="rejected",
        reviewer="qa-reviewer",
        notes="Needs tighter threshold",
        manifest_path=m_path,
        history_path=h_path,
        sources_root=tmp_path,
    )
    assert rejected.review_status == "rejected"
    assert approved_obligations_from_manifest(load_provenance_manifest(m_path)) == []
    assert len(h_path.read_text(encoding="utf-8").splitlines()) == 1


def test_human_approval_verifies_sha256_and_preserves_audit_history(tmp_path: Path) -> None:
    m_path, h_path, src_file = _make_sample_manifest(tmp_path)

    approved = record_human_review(
        obligation_id="real-test-01",
        decision="approved",
        reviewer="compliance-lead",
        notes="Verified against RBI circular para 2",
        manifest_path=m_path,
        history_path=h_path,
        sources_root=tmp_path,
    )
    assert approved.review_status == "approved"
    assert approved.reviewer == "compliance-lead"
    assert approved.verified_at_utc is not None

    obs = approved_obligations_from_manifest(load_provenance_manifest(m_path))
    assert len(obs) == 1
    assert obs[0].verified_by == "human"

    # Tampering with source file must fail SHA-256 verification on subsequent review
    src_file.write_text("Tampered circular text", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        record_human_review(
            obligation_id="real-test-01",
            decision="rejected",
            reviewer="compliance-lead",
            manifest_path=m_path,
            history_path=h_path,
            sources_root=tmp_path,
        )


def test_evaluate_predictions_detailed_handles_fp_fn_and_threshold_mismatch() -> None:
    g1 = Obligation(
        obligation_id="g1",
        document_id="DOC-1",
        clause_id="DOC-1::c1",
        quote="q1",
        subject="s1",
        action="require",
        threshold=ThresholdSpec(value=30, unit="days", comparator="<="),
    )
    g2 = Obligation(
        obligation_id="g2",
        document_id="DOC-2",
        clause_id="DOC-2::c1",
        quote="q2",
        subject="s2",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    # p1 matches g1 key but wrong threshold; p_fp is false positive; g2 is missed (FN)
    p1 = g1.model_copy(
        update={
            "obligation_id": "p1",
            "threshold": ThresholdSpec(value=60, unit="days", comparator="<="),
        }
    )
    p_fp = Obligation(
        obligation_id="p_fp",
        document_id="DOC-1",
        clause_id="DOC-1::c99",
        quote="q99",
        subject="s99",
        action="disclose",
    )

    overall, per_doc = evaluate_predictions_detailed([g1, g2], [p1, p_fp])
    assert overall.precision == pytest.approx(0.5)
    assert overall.recall == pytest.approx(0.5)
    assert overall.f1 == pytest.approx(0.5)
    assert overall.threshold_exact_match == pytest.approx(0.0)
    assert per_doc["DOC-1"].precision == pytest.approx(0.5)
    assert per_doc["DOC-1"].recall == pytest.approx(1.0)
    assert per_doc["DOC-2"].recall == pytest.approx(0.0)


def test_real_gold_manifest_is_valid_and_honestly_pending() -> None:
    manifest = load_provenance_manifest()
    assert 10 <= len(manifest.records) <= 15
    assert len({r.obligation_id for r in manifest.records}) == len(manifest.records)
    assert all(r.source_url.startswith("https://www.rbi.org.in/") for r in manifest.records)
    # Never auto-mark unreviewed records as human-approved
    for rec in manifest.records:
        if rec.review_status == "pending":
            assert rec.reviewer is None
            assert rec.verified_at_utc is None


def test_saved_real_a1_eval_artifact_reproduces_offline() -> None:
    import json
    import re

    from tests.eval.run import EvalRunArtifact

    art_path = Path(__file__).resolve().parents[1] / "fixtures" / "gold" / "a1_real_eval_run.json"
    artifact = EvalRunArtifact.model_validate_json(art_path.read_text(encoding="utf-8"))
    assert re.fullmatch(r"b10-real-a1-\d{8}T\d{6}Z", artifact.run_id)
    assert artifact.model_id == "minimaxai/minimax-m3.1-flash"
    assert artifact.gold_verification_status == "human_approved"
    assert len(artifact.raw_predictions) == 14
    assert artifact.overall_metrics.raw_prediction_count == 14
    assert artifact.overall_metrics.evaluated_prediction_count == 14
    assert artifact.overall_metrics.tp == 14
    assert artifact.overall_metrics.fp == 0
    assert artifact.overall_metrics.fn == 0
    assert artifact.overall_metrics.precision == pytest.approx(1.0)
    assert artifact.overall_metrics.recall == pytest.approx(1.0)
    assert artifact.overall_metrics.f1 == pytest.approx(1.0)
    assert artifact.overall_metrics.threshold_exact_match_numerator == 5
    assert artifact.overall_metrics.threshold_exact_match_denominator == 5
    assert artifact.overall_metrics.matched_threshold_exact_match == pytest.approx(1.0)
    assert artifact.overall_metrics.matched_threshold_denominator == 5
    assert len(artifact.matched_pairs) == 14
    assert len(artifact.unmatched_predictions) == 0
    assert len(artifact.unmatched_gold) == 0

    manifest = load_provenance_manifest()
    gold_refs = approved_obligations_from_manifest(manifest)
    assert len(gold_refs) == 14
    preds = [
        Obligation(
            obligation_id=f"offline-pred-{i}",
            version=1,
            document_id=p["document_id"],
            clause_id=p["clause_id"],
            quote=p["quote"],
            subject=p["subject"],
            action=p["action"],
            condition=p["condition"],
            threshold=ThresholdSpec.model_validate(p["threshold"]) if p["threshold"] else None,
            exceptions=p["exceptions"],
            effective_date=p["effective_date"],
            has_ocr=False,
            min_confidence=1.0,
            is_scanned_doc=False,
            verified_by="maker_checker",
        )
        for i, p in enumerate(artifact.raw_predictions, start=1)
    ]
    overall, per_doc = evaluate_predictions_detailed(gold_refs, preds)
    assert overall == artifact.overall_metrics
    assert per_doc == artifact.per_document_metrics
    assert len(per_doc) == 3
    assert json.loads(art_path.read_text(encoding="utf-8"))["gold_dataset"] == manifest.dataset_name


def test_duplicate_predictions_counted_as_false_positives() -> None:
    g1 = Obligation(
        obligation_id="g1",
        document_id="DOC-1",
        clause_id="DOC-1::c1",
        quote="q1",
        subject="s1",
        action="require",
    )
    p1 = g1.model_copy(update={"obligation_id": "p1"})
    p2 = g1.model_copy(update={"obligation_id": "p2"})

    overall, _ = evaluate_predictions_detailed([g1], [p1, p2])
    assert overall.raw_prediction_count == 2
    assert overall.evaluated_prediction_count == 2
    assert overall.tp == 1
    assert overall.fp == 1
    assert overall.fn == 0
    assert overall.precision == pytest.approx(0.5)
    assert overall.recall == pytest.approx(1.0)


def test_multiple_distinct_obligations_same_clause_and_action_match_by_evidence() -> None:
    g1 = Obligation(
        obligation_id="g1",
        document_id="DOC-1",
        clause_id="DOC-1::para-5",
        quote="KFS shall be provided with a unique proposal number.",
        subject="KFS unique proposal number",
        action="require",
        threshold=None,
    )
    g2 = Obligation(
        obligation_id="g2",
        document_id="DOC-1",
        clause_id="DOC-1::para-5",
        quote="KFS shall have a validity period of at least three working days.",
        subject="KFS validity period",
        action="require",
        threshold=ThresholdSpec(value=3, unit="working_days", comparator=">="),
    )
    # Predictions arrive in reverse order; evidence matching pairs each to its own gold record
    p_val = g2.model_copy(update={"obligation_id": "p2"})
    p_prop = g1.model_copy(update={"obligation_id": "p1"})

    overall, _ = evaluate_predictions_detailed([g1, g2], [p_val, p_prop])
    assert overall.tp == 2
    assert overall.fp == 0
    assert overall.fn == 0
    assert overall.precision == pytest.approx(1.0)
    assert overall.recall == pytest.approx(1.0)
    assert overall.threshold_exact_match_numerator == 1
    assert overall.threshold_exact_match_denominator == 1


@pytest.mark.parametrize(
    ("gold_comp", "pred_comp", "expected_match"),
    [
        ("==", "exact", True),
        ("exact", "==", True),
        ("<=", "max", True),
        ("max", "<=", True),
        (">=", "min", True),
        ("min", ">=", True),
        ("<", "<=", False),
        (">", ">=", False),
        ("==", "<=", False),
        ("==", "!=", False),
        ("<=", ">=", False),
    ],
)
def test_threshold_comparator_aliases_and_distinct_comparators(
    gold_comp: str,
    pred_comp: str,
    expected_match: bool,
) -> None:
    g = Obligation(
        obligation_id="g-cmp",
        document_id="DOC-1",
        clause_id="DOC-1::c1",
        quote="q",
        subject="s",
        action="require",
        threshold=ThresholdSpec(value=1, unit="working_days", comparator=gold_comp),  # type: ignore[arg-type]
    )
    p = g.model_copy(
        update={
            "obligation_id": "p-cmp",
            "threshold": ThresholdSpec(value=1, unit="working_days", comparator=pred_comp),  # type: ignore[arg-type]
        }
    )
    overall, _ = evaluate_predictions_detailed([g], [p])
    assert overall.threshold_exact_match_denominator == 1
    assert overall.threshold_exact_match_numerator == (1 if expected_match else 0)
    # Original comparator strings must remain preserved on the underlying objects
    assert g.threshold is not None and g.threshold.comparator == gold_comp
    assert p.threshold is not None and p.threshold.comparator == pred_comp


def test_threshold_denominator_counts_unmatched_gold_thresholds_as_failures() -> None:
    g1 = Obligation(
        obligation_id="g1",
        document_id="DOC-1",
        clause_id="DOC-1::c1",
        quote="q1",
        subject="s1",
        action="require",
        threshold=ThresholdSpec(value=30, unit="days", comparator="<="),
    )
    g2 = Obligation(
        obligation_id="g2",
        document_id="DOC-1",
        clause_id="DOC-1::c2",
        quote="q2",
        subject="s2",
        action="require",
        threshold=ThresholdSpec(value=1, unit="working_days", comparator="=="),
    )
    # Only g1 is predicted; g2 is omitted (FN)
    p1 = g1.model_copy(update={"obligation_id": "p1"})
    overall, _ = evaluate_predictions_detailed([g1, g2], [p1])
    assert overall.threshold_exact_match_numerator == 1
    assert overall.threshold_exact_match_denominator == 2
    assert overall.threshold_exact_match == pytest.approx(0.5)
    assert overall.matched_threshold_denominator == 1
    assert overall.matched_threshold_exact_match == pytest.approx(1.0)
