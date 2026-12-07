"""Run frozen A1Extractor once on the independent held-out RBI dataset."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from src.agents.a1_extractor import PROMPT_PATH as A1_PROMPT_PATH
from src.agents.a1_extractor import (
    A1Extractor,
    _RawExtractionResponse,
    normalise_indian_threshold,
)
from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.checks.c1_grounding import ground
from src.checks.c3_comparator import normalise_amount
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.obligation import Obligation, ThresholdSpec
from tests.eval.run import evaluate_predictions_detailed, score_extraction_with_details

HELD_OUT_DIR = Path(__file__).resolve().parents[1] / "evaluation" / "held_out" / "rbi"
MANIFEST_PATH = HELD_OUT_DIR / "benchmark_manifest.json"
EVAL_OUTPUT_PATH = HELD_OUT_DIR / "held_out_eval_run.json"


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    gold_path = Path(__file__).resolve().parents[1] / manifest["gold_dataset"]["path"]
    clauses_path = Path(__file__).resolve().parents[1] / manifest["clauses_dataset"]["path"]

    # Verify frozen checksums before execution
    assert hashlib.sha256(gold_path.read_bytes()).hexdigest() == manifest["gold_dataset"]["sha256"]
    assert (
        hashlib.sha256(clauses_path.read_bytes()).hexdigest()
        == manifest["clauses_dataset"]["sha256"]
    )
    assert (
        hashlib.sha256(A1_PROMPT_PATH.read_bytes()).hexdigest()
        == (manifest["frozen_prompt"]["sha256"])
    )

    gold_data = json.loads(gold_path.read_text(encoding="utf-8"))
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

    clauses = [
        Clause.model_validate(c) for c in json.loads(clauses_path.read_text(encoding="utf-8"))
    ]
    by_doc: dict[str, list[Clause]] = {}
    for c in clauses:
        by_doc.setdefault(c.document_id, []).append(c)

    configs = load_model_configs()
    a1_cfg = configs["a1"]
    client = LLMClient(slot="a1", config=a1_cfg, use_cache=False)
    a1 = A1Extractor(client=client)

    raw_predictions: list[dict] = []
    extracted_obs: list[Obligation] = []
    c1_results: list[dict] = []
    external_calls = 0

    for c in clauses:
        doc_clauses = by_doc[c.document_id]
        reg = ClauseRegistry(
            document_id=c.document_id,
            full_text="\n".join(dc.text for dc in doc_clauses),
            clauses=doc_clauses,
        )
        user_msg = f"[1] ({c.heading_path[-1] if c.heading_path else c.clause_id})\n{c.text}"
        parsed, usage = client.complete(
            a1._system_prompt,
            user_msg,
            schema=_RawExtractionResponse,
        )
        assert isinstance(parsed, _RawExtractionResponse)
        external_calls += 1

        for idx, item in enumerate(parsed.obligations, start=1):
            norm_threshold = normalise_indian_threshold(item.quote, item.threshold)
            g_res = ground(item.quote, reg)
            c1_results.append(
                {
                    "clause_id": c.clause_id,
                    "grounded": g_res.grounded,
                    "reason": g_res.reason,
                    "char_offset": g_res.char_offset,
                }
            )
            raw_predictions.append(
                {
                    "document_id": c.document_id,
                    "clause_id": c.clause_id,
                    "clause_index": item.clause_index,
                    "quote": item.quote,
                    "subject": item.subject,
                    "action": item.action,
                    "condition": item.condition,
                    "raw_threshold": item.threshold.model_dump(mode="json")
                    if item.threshold
                    else None,
                    "threshold": norm_threshold.model_dump(mode="json") if norm_threshold else None,
                    "exceptions": item.exceptions,
                    "effective_date": item.effective_date.isoformat()
                    if item.effective_date
                    else None,
                    "model_used": usage.model,
                    "cached": usage.cached,
                    "c1_grounded": g_res.grounded,
                }
            )
            extracted_obs.append(
                Obligation(
                    obligation_id=f"heldout-pred-{c.clause_id}-{idx}",
                    version=1,
                    document_id=c.document_id,
                    clause_id=c.clause_id,
                    quote=item.quote,
                    subject=item.subject,
                    action=item.action,
                    condition=item.condition,
                    threshold=norm_threshold,
                    exceptions=item.exceptions,
                    effective_date=item.effective_date,
                    has_ocr=False,
                    min_confidence=1.0,
                    is_scanned_doc=False,
                    verified_by="maker_checker",
                )
            )

    overall_metrics, matched_pairs, unmatched_preds, unmatched_gold = score_extraction_with_details(
        gold_obs, extracted_obs
    )
    _, per_doc_metrics = evaluate_predictions_detailed(gold_obs, extracted_obs)

    # Strict threshold match (without comparator alias canonicalisation)
    gold_by_id = {g.obligation_id: g for g in gold_obs}
    strict_num = 0
    for mp in matched_pairs:
        g = gold_by_id[mp["gold_obligation_id"]]
        if g.threshold is None or mp["pred_threshold"] is None:
            continue
        pt = ThresholdSpec.model_validate(mp["pred_threshold"])
        gv = normalise_amount(g.threshold.value, g.threshold.unit)
        pv = normalise_amount(pt.value, pt.unit)
        if gv == pv and g.threshold.comparator == pt.comparator:
            strict_num += 1

    now = datetime.now(UTC)
    run_id = f"heldout-a1-{now.strftime('%Y%m%dT%H%M%SZ')}"
    output = {
        "run_id": run_id,
        "timestamp_utc": now.isoformat(),
        "model_id": a1_cfg.model,
        "prompt_version": manifest["frozen_prompt"]["version"],
        "prompt_sha256": manifest["frozen_prompt"]["sha256"],
        "gold_dataset_version": manifest["gold_dataset"]["version"],
        "gold_dataset_sha256": manifest["gold_dataset"]["sha256"],
        "evaluator_sha256": manifest["evaluator"]["sha256"],
        "execution_mode": "LIVE_NIM",
        "external_calls": external_calls,
        "cache_hits": 0,
        "c1_grounded_count": sum(1 for c in c1_results if c["grounded"]),
        "c1_total_predictions": len(c1_results),
        "overall_metrics": overall_metrics.model_dump(),
        "strict_threshold_exact_match_numerator": strict_num,
        "strict_threshold_exact_match_denominator": (
            overall_metrics.threshold_exact_match_denominator
        ),
        "per_document_metrics": {k: v.model_dump() for k, v in per_doc_metrics.items()},
        "matched_pairs": matched_pairs,
        "unmatched_predictions": unmatched_preds,
        "unmatched_gold": unmatched_gold,
        "raw_predictions": raw_predictions,
    }
    EVAL_OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        json.dumps(
            {
                k: output[k]
                for k in (
                    "run_id",
                    "model_id",
                    "prompt_version",
                    "external_calls",
                    "cache_hits",
                    "c1_grounded_count",
                    "c1_total_predictions",
                    "overall_metrics",
                    "strict_threshold_exact_match_numerator",
                    "strict_threshold_exact_match_denominator",
                    "per_document_metrics",
                )
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
