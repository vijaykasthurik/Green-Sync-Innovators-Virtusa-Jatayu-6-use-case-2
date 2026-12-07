import hashlib
import json
from pathlib import Path

import pytest

from src.contracts.obligation import Obligation, ThresholdSpec
from tests.eval.run import score_extraction_with_details

REPO_ROOT = Path(__file__).resolve().parents[2]
HELD_OUT_DIR = REPO_ROOT / "evaluation" / "held_out" / "rbi"


def test_held_out_benchmark_manifest_checksums_and_offline_reproducibility() -> None:
    manifest = json.loads((HELD_OUT_DIR / "benchmark_manifest.json").read_text(encoding="utf-8"))
    gold_path = REPO_ROOT / manifest["gold_dataset"]["path"]
    clauses_path = REPO_ROOT / manifest["clauses_dataset"]["path"]
    prompt_path = REPO_ROOT / manifest["frozen_prompt"]["path"]
    eval_path = REPO_ROOT / manifest["evaluator"]["path"]

    assert hashlib.sha256(gold_path.read_bytes()).hexdigest() == manifest["gold_dataset"]["sha256"]
    assert (
        hashlib.sha256(clauses_path.read_bytes()).hexdigest()
        == manifest["clauses_dataset"]["sha256"]
    )
    assert (
        hashlib.sha256(prompt_path.read_bytes()).hexdigest() == manifest["frozen_prompt"]["sha256"]
    )
    assert hashlib.sha256(eval_path.read_bytes()).hexdigest() == manifest["evaluator"]["sha256"]

    for src in manifest["circular_sources"]:
        src_file = REPO_ROOT / src["source_file"]
        assert src_file.exists()
        assert hashlib.sha256(src_file.read_bytes()).hexdigest() == src["source_sha256"]

    gold_data = json.loads(gold_path.read_text(encoding="utf-8"))
    assert gold_data["frozen_before_a1_run"] is True
    gold_obs = [
        Obligation(
            obligation_id=r["obligation_id"],
            version=1,
            document_id=r["document_id"],
            clause_id=r["clause_id"],
            quote=r["quote"],
            subject=r["subject"],
            action=r["action"],
            condition=r["condition"],
            threshold=ThresholdSpec.model_validate(r["threshold"]) if r["threshold"] else None,
            exceptions=r["exceptions"],
            effective_date=r["effective_date"],
            has_ocr=False,
            min_confidence=1.0,
            is_scanned_doc=False,
            verified_by="human",
        )
        for r in gold_data["records"]
    ]

    run_art = json.loads((HELD_OUT_DIR / "held_out_eval_run.json").read_text(encoding="utf-8"))
    assert run_art["prompt_sha256"] == manifest["frozen_prompt"]["sha256"]
    assert run_art["gold_dataset_sha256"] == manifest["gold_dataset"]["sha256"]
    assert run_art["cache_hits"] == 0
    assert run_art["external_calls"] == 12

    preds = [
        Obligation(
            obligation_id=f"repro-heldout-{i}",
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
        for i, p in enumerate(run_art["raw_predictions"])
    ]
    metrics, _, _, _ = score_extraction_with_details(gold_obs, preds)
    assert metrics.tp == 10
    assert metrics.fp == 2
    assert metrics.fn == 2
    assert metrics.precision == pytest.approx(0.8333)
    assert metrics.recall == pytest.approx(0.8333)
    assert metrics.f1 == pytest.approx(0.8333)
    assert metrics.threshold_exact_match_numerator == 0
    assert metrics.threshold_exact_match_denominator == 1
