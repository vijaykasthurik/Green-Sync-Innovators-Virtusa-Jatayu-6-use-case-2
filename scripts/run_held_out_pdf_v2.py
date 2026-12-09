"""Score the integrated Track A -> Track B pipeline ONCE end-to-end from PDF on rbi_pdf_v2."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from scripts.track_b_e2e import _StrictTrackingClient
from src.agents.a1_extractor import PROMPT_PATH as A1_PROMPT_PATH
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.base import load_model_configs
from src.agents.client import (
    FamilyGuard,
    build_independence_summary,
    build_maker_checker_deltas,
    summarize_key_telemetry,
)
from src.audit.c6 import AuditLog
from src.checks.c2_double_read import double_read_threshold
from src.contracts.clause import ClauseRegistry
from src.contracts.enums import DocType
from src.contracts.obligation import Obligation, ThresholdSpec
from src.docintel.api import process_document, track_a_audit_context
from src.orchestrator.machine import PipelineMachine
from src.report.store import resolve_execution_mode, resolve_model_ids
from tests.eval.run import score_extraction_with_details

HELD_OUT_V2_DIR = Path(__file__).resolve().parents[1] / "evaluation" / "held_out" / "rbi_pdf_v2"
GOLD_PATH = HELD_OUT_V2_DIR / "held_out_pdf_gold.json"
MANIFEST_PATH = HELD_OUT_V2_DIR / "benchmark_manifest.json"
EVAL_OUTPUT_PATH = HELD_OUT_V2_DIR / "held_out_eval_run.json"

PDF_SOURCES = [
    "tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf",
    "tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf",
]


def _build_frozen_manifest(gold_bytes: bytes) -> dict:
    repo_root = Path(__file__).resolve().parents[1]
    manifest = {
        "manifest_version": "rbi_held_out_pdf_benchmark_v2",
        "split": "held_out_unseen_pdf",
        "frozen_at_utc": datetime.now(UTC).isoformat(),
        "gold_dataset": {
            "path": "evaluation/held_out/rbi_pdf_v2/held_out_pdf_gold.json",
            "version": "rbi_held_out_pdf_v2",
            "sha256": hashlib.sha256(gold_bytes).hexdigest(),
        },
        "pdf_sources": [
            {
                "path": p,
                "sha256": hashlib.sha256((repo_root / p).read_bytes()).hexdigest(),
            }
            for p in PDF_SOURCES
        ],
        "frozen_prompt": {
            "path": "src/agents/prompts/a1_extractor.md",
            "sha256": hashlib.sha256(A1_PROMPT_PATH.read_bytes()).hexdigest(),
        },
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    gold_bytes = GOLD_PATH.read_bytes()
    gold_data = json.loads(gold_bytes.decode("utf-8"))
    manifest = _build_frozen_manifest(gold_bytes)
    target_ids = set(gold_data["target_clause_ids"])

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

    configs = load_model_configs()
    llm_records: list[dict] = []
    family_guard = FamilyGuard()
    a1 = A1Extractor(
        _StrictTrackingClient(
            slot="a1",
            config=configs["a1"],
            use_cache=False,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a1"].paired_with or ""),
        )
    )
    a2 = A2BlindVerifier(
        _StrictTrackingClient(
            slot="a2",
            config=configs["a2"],
            use_cache=False,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a2"].paired_with or ""),
        )
    )

    repo_root = Path(__file__).resolve().parents[1]
    all_verified: list[Obligation] = []
    all_disputed: list[Obligation] = []
    all_rejected: list[dict] = []
    all_quarantined: list[dict] = []
    all_escalations: list[dict] = []
    c2_checks: list[dict] = []
    coverage_reports: list[dict] = []

    run_id = f"heldout-pdf-v2-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    audit = AuditLog(db_path=repo_root / "storage" / "audit" / f"{run_id}.db")
    machine = PipelineMachine(a1, a2, audit_log=audit)

    for rel_pdf in PDF_SOURCES:
        with track_a_audit_context(audit, run_id):
            rec, full_reg = process_document(str(repo_root / rel_pdf), DocType.CIRCULAR)
        sub_clauses = [c for c in full_reg.clauses if c.clause_id in target_ids]
        sub_reg = ClauseRegistry(
            document_id=full_reg.document_id,
            clauses=sub_clauses,
            full_text="\n".join(c.text for c in sub_clauses),
        )
        l3 = machine.run_layer3(sub_reg, record=rec, trace_id=run_id)
        if l3.coverage_report is not None:
            coverage_reports.append(
                {
                    "document_id": rec.document_id,
                    **l3.coverage_report.model_dump(mode="json"),
                }
            )
        all_verified.extend(l3.verified_obligations)
        all_disputed.extend(l3.disputed_obligations)
        all_quarantined.extend(
            q.model_dump(mode="json") for q in l3.quarantined_obligations
        )
        all_rejected.extend(
            {"clause_id": r.obligation.clause_id, "quote": r.obligation.quote, "reason": r.reason}
            for r in l3.rejections
        )
        all_escalations.extend(
            {"document_id": rec.document_id, **esc.model_dump(mode="json")}
            for esc in l3.escalations
        )
        for ob in l3.verified_obligations:
            c2 = double_read_threshold(ob)
            c2_checks.append(
                {
                    "obligation_id": ob.obligation_id,
                    "clause_id": ob.clause_id,
                    "agreed": c2.agreed,
                    "status": c2.status,
                }
            )

    audit_verified = audit.verify_chain()
    audit.close()

    # Evaluate verified maker-checker obligations AND union(verified + disputed) separately
    v_metrics, v_matched, v_unmatched, v_missed = score_extraction_with_details(
        gold_obs, all_verified
    )
    all_extracted = [*all_verified, *all_disputed]
    a_metrics, _, _, _ = score_extraction_with_details(gold_obs, all_extracted)

    models_summary = build_independence_summary(llm_records, configs, family_guard=family_guard)
    per_key_tel, http_429_by_key, total_429 = summarize_key_telemetry(llm_records)
    mc_deltas = build_maker_checker_deltas(
        verified_count=len(all_verified),
        disputed_count=len(all_disputed),
        a1_a2_same_family=bool(models_summary.get("a1_a2_same_family")),
    )

    out = {
        "run_id": run_id,
        "mode": resolve_execution_mode(llm_records, configs, offline=False),
        "model_ids": resolve_model_ids(llm_records, configs),
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "dataset": "rbi_held_out_pdf_v2",
        "manifest_sha256": hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest(),
        "gold_sha256": manifest["gold_dataset"]["sha256"],
        "prompt_sha256": manifest["frozen_prompt"]["sha256"],
        "pdf_sources": manifest["pdf_sources"],
        "audit_verified": audit_verified,
        "models": models_summary,
        "a1_a2_same_family": models_summary.get("a1_a2_same_family"),
        "a3_a4_same_family": models_summary.get("a3_a4_same_family"),
        "independence_note": models_summary.get("independence_note"),
        "maker_checker_deltas": mc_deltas,
        "per_key_telemetry": per_key_tel,
        "http_429_count": total_429,
        "http_429_by_key": http_429_by_key,
        "coverage_reports": coverage_reports,
        "verified_only_metrics": v_metrics.model_dump(mode="json"),
        "verified_only_details": {
            "matched": v_matched,
            "unmatched_predictions": v_unmatched,
            "missed_gold": v_missed,
        },
        "verified_plus_disputed_metrics": a_metrics.model_dump(mode="json"),
        "quarantined_obligations": all_quarantined,
        "rejected_quotes": all_rejected,
        "escalations": all_escalations,
        "disputed_obligations": [ob.model_dump(mode="json") for ob in all_disputed],
        "c2_checks": c2_checks,
        "disputed_count": len(all_disputed),
    }
    EVAL_OUTPUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    vm = out["verified_only_metrics"]
    am = out["verified_plus_disputed_metrics"]
    print(
        f"rbi_pdf_v2 verified_only: P={vm['precision']:.4f} R={vm['recall']:.4f} "
        f"F1={vm['f1']:.4f} thresh={vm['threshold_exact_match']:.4f} "
        f"| with_disputed: P={am['precision']:.4f} R={am['recall']:.4f} F1={am['f1']:.4f} "
        f"thresh={am['threshold_exact_match']:.4f} rejected={len(all_rejected)}"
    )


if __name__ == "__main__":
    main()
