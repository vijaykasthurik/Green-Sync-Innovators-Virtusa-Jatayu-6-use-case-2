"""Run genuine A1Extractor evaluation on real RBI regulatory circular clauses (Track B B10)."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from src.agents.a1_extractor import PROMPT_PATH as A1_PROMPT_PATH
from src.agents.a1_extractor import A1Extractor
from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.contracts.clause import Clause
from src.contracts.obligation import Obligation
from tests.eval.provenance import (
    DEFAULT_MANIFEST_PATH,
    approved_obligations_from_manifest,
    load_provenance_manifest,
)
from tests.eval.run import (
    EvalRunArtifact,
    evaluate_predictions_detailed,
    record_scoreboard,
    score_extraction_with_details,
)

GOLD_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "gold"
BENCHMARK_CLAUSES_PATH = GOLD_DIR / "real_benchmark_clauses.json"
EVAL_ARTIFACT_PATH = GOLD_DIR / "a1_real_eval_run.json"
SCOREBOARD_PATH = GOLD_DIR / "scoreboard.jsonl"


def main() -> None:
    manifest = load_provenance_manifest(DEFAULT_MANIFEST_PATH)
    raw_clauses = json.loads(BENCHMARK_CLAUSES_PATH.read_text(encoding="utf-8"))
    clauses = [Clause.model_validate(c) for c in raw_clauses]

    # Group clauses by genuine source document (never passing gold labels to A1)
    by_doc: dict[str, list[Clause]] = {}
    for c in clauses:
        by_doc.setdefault(c.document_id, []).append(c)

    configs = load_model_configs()
    a1_cfg = configs["a1"]
    client = LLMClient(slot="a1", config=a1_cfg)
    a1 = A1Extractor(client=client)

    prompt_sha = hashlib.sha256(A1_PROMPT_PATH.read_bytes()).hexdigest()[:12]
    prompt_version = f"a1_extractor.md@{prompt_sha}"

    extracted_obs: list[Obligation] = []
    raw_predictions: list[dict] = []
    cache_hits = 0
    external_calls = 0

    for c in clauses:
        # Call LLMClient per clause (smaller prompt/output, uses cache + 35 RPM limiter)
        doc_id = c.document_id
        user_msg = f"[1] ({c.heading_path[-1] if c.heading_path else c.clause_id})\n{c.text}"
        from src.agents.a1_extractor import _RawExtractionResponse, normalise_indian_threshold

        parsed, usage = client.complete(
            a1._system_prompt,
            user_msg,
            schema=_RawExtractionResponse,
        )
        assert isinstance(parsed, _RawExtractionResponse)
        if usage.cached:
            cache_hits += 1
        else:
            external_calls += 1

        for idx, item in enumerate(parsed.obligations, start=1):
            cid = c.clause_id
            norm_threshold = normalise_indian_threshold(item.quote, item.threshold)
            raw_predictions.append(
                {
                    "document_id": doc_id,
                    "clause_id": cid,
                    "clause_index": item.clause_index,
                    "quote": item.quote,
                    "subject": item.subject,
                    "action": item.action,
                    "condition": item.condition,
                    "threshold": norm_threshold.model_dump(mode="json") if norm_threshold else None,
                    "exceptions": item.exceptions,
                    "effective_date": item.effective_date.isoformat()
                    if item.effective_date
                    else None,
                    "model_used": usage.model,
                    "cached": usage.cached,
                }
            )
            extracted_obs.append(
                Obligation(
                    obligation_id=f"pred-{doc_id}-{idx}",
                    version=1,
                    document_id=doc_id,
                    clause_id=cid,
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

    approved = approved_obligations_from_manifest(manifest)
    if len(approved) == len(manifest.records):
        gold_refs = approved
        gold_status = "human_approved"
    else:
        gold_refs = [r.to_reference_obligation() for r in manifest.records]
        pending_count = sum(1 for r in manifest.records if r.review_status == "pending")
        gold_status = f"pending_human_review ({pending_count}/{len(manifest.records)} pending)"

    overall, matched_pairs, unmatched_predictions, unmatched_gold = score_extraction_with_details(
        gold_refs, extracted_obs
    )
    _, per_doc = evaluate_predictions_detailed(gold_refs, extracted_obs)
    run_id = f"b10-real-a1-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    artifact = EvalRunArtifact(
        run_id=run_id,
        timestamp_utc=datetime.now(UTC).isoformat(),
        model_id=a1_cfg.model,
        prompt_version=prompt_version,
        execution_mode="CACHE_HIT" if external_calls == 0 else "LIVE_NIM",
        cache_hits=cache_hits,
        external_calls=external_calls,
        source_hashes={s["document_id"]: s["sha256"] for s in manifest.sources},
        gold_dataset=manifest.dataset_name,
        gold_verification_status=gold_status,
        overall_metrics=overall,
        per_document_metrics=per_doc,
        matched_pairs=matched_pairs,
        unmatched_predictions=unmatched_predictions,
        unmatched_gold=unmatched_gold,
        raw_predictions=raw_predictions,
    )
    EVAL_ARTIFACT_PATH.write_text(artifact.model_dump_json(indent=2) + "\n", encoding="utf-8")
    record_scoreboard(SCOREBOARD_PATH, run_id, "A1Extractor_real_rbi", overall)
    print(
        json.dumps(
            {
                "run_id": run_id,
                "model_id": a1_cfg.model,
                "execution_mode": artifact.execution_mode,
                "cache_hits": cache_hits,
                "external_calls": external_calls,
                "gold_verification_status": gold_status,
                "overall_metrics": overall.model_dump(),
                "per_document_metrics": {k: v.model_dump() for k, v in per_doc.items()},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
