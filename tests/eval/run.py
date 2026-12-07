import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from src.checks.c3_comparator import normalise_amount
from src.contracts.obligation import Obligation

DEFAULT_GOLD = Path(__file__).resolve().parents[1] / "fixtures" / "gold" / "obligations.jsonl"


class Metrics(BaseModel):
    precision: float
    recall: float
    f1: float
    threshold_exact_match: float
    total_gold: int
    total_got: int
    raw_prediction_count: int = 0
    evaluated_prediction_count: int = 0
    gold_count: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    threshold_exact_match_numerator: int = 0
    threshold_exact_match_denominator: int = 0
    matched_threshold_exact_match: float = 1.0
    matched_threshold_denominator: int = 0
    matching_policy: str = "one_to_one_by_clause_action_and_evidence_no_silent_dedup"


_COMPARATOR_ALIASES: dict[str, str] = {
    "exact": "==",
    "max": "<=",
    "min": ">=",
}


def canonicalise_comparator(comparator: str) -> str:
    """Map semantically equivalent ThresholdSpec comparators to a canonical form."""
    return _COMPARATOR_ALIASES.get(comparator, comparator)


def _token_jaccard(a: str, b: str) -> float:
    ta = set(a.lower().split())
    tb = set(b.lower().split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


class ScoreboardEntry(BaseModel):
    run_id: str
    component: str
    metrics: Metrics
    recorded_at: str


def load_gold(path: Path | None = None) -> list[Obligation]:
    p = path or DEFAULT_GOLD
    out: list[Obligation] = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        data = json.loads(line)
        if "obligation" in data:
            out.append(Obligation.model_validate(data["obligation"]))
        else:
            out.append(Obligation.model_validate(data))
    return out


def _key(ob: Obligation) -> tuple[str, str]:
    return (ob.clause_id, ob.action)


def score_extraction_with_details(
    gold: list[Obligation], got: list[Obligation]
) -> tuple[Metrics, list[dict], list[dict], list[dict]]:
    """Compute micro precision, recall, F1, threshold exact-match and match details.

    Matching policy: deterministic one-to-one matching by (clause_id, action) ranked
    by quote and subject token similarity, without silent deduplication.
    Supports multiple distinct obligations in the same clause with identical actions
    while penalizing duplicate predictions as FPs.
    """
    gold_by_key: dict[tuple[str, str], list[tuple[int, Obligation]]] = {}
    for g_idx, g in enumerate(gold):
        gold_by_key.setdefault(_key(g), []).append((g_idx, g))

    scored_candidates: list[tuple[float, int, int, Obligation, Obligation]] = []
    for p_idx, pred in enumerate(got):
        k = _key(pred)
        for g_idx, g in gold_by_key.get(k, []):
            q_sim = _token_jaccard(g.quote, pred.quote)
            s_sim = _token_jaccard(g.subject, pred.subject)
            score = (0.7 * q_sim) + (0.3 * s_sim)
            scored_candidates.append((score, -g_idx, -p_idx, g, pred))

    scored_candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    matched_gold_ids: set[str] = set()
    matched_pred_indices: set[int] = set()
    matched_pairs: list[dict] = []
    matched_obs_pairs: list[tuple[Obligation, Obligation]] = []

    for _score, _neg_g, neg_p, g_match, pred in scored_candidates:
        p_idx = -neg_p
        if g_match.obligation_id in matched_gold_ids or p_idx in matched_pred_indices:
            continue
        matched_gold_ids.add(g_match.obligation_id)
        matched_pred_indices.add(p_idx)
        matched_obs_pairs.append((g_match, pred))
        matched_pairs.append(
            {
                "gold_obligation_id": g_match.obligation_id,
                "pred_index": p_idx,
                "pred_obligation_id": pred.obligation_id,
                "clause_id": pred.clause_id,
                "action": pred.action,
                "gold_threshold": (
                    g_match.threshold.model_dump(mode="json") if g_match.threshold else None
                ),
                "pred_threshold": (
                    pred.threshold.model_dump(mode="json") if pred.threshold else None
                ),
            }
        )

    matched_pairs.sort(key=lambda d: d["pred_index"])
    unmatched_predictions: list[dict] = []
    for idx, pred in enumerate(got):
        if idx in matched_pred_indices:
            continue
        k = _key(pred)
        reason = (
            "duplicate_key_for_matched_gold" if k in gold_by_key else "unmatched_clause_or_action"
        )
        unmatched_predictions.append(
            {
                "pred_index": idx,
                "pred_obligation_id": pred.obligation_id,
                "document_id": pred.document_id,
                "clause_id": pred.clause_id,
                "action": pred.action,
                "subject": pred.subject,
                "reason": reason,
            }
        )

    unmatched_gold = [
        {
            "gold_obligation_id": g.obligation_id,
            "document_id": g.document_id,
            "clause_id": g.clause_id,
            "action": g.action,
            "subject": g.subject,
        }
        for g in gold
        if g.obligation_id not in matched_gold_ids
    ]

    tp = len(matched_pairs)
    fp = len(unmatched_predictions)
    fn = len(unmatched_gold)
    precision = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if not gold else 0.0)
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    all_gold_thresh_count = sum(1 for g in gold if g.threshold is not None)
    thresh_pairs = [(g, p) for g, p in matched_obs_pairs if g.threshold is not None]
    matched_thresh_denom = len(thresh_pairs)
    thresh_num = 0
    for g_ob, x_ob in thresh_pairs:
        if x_ob.threshold is None or g_ob.threshold is None:
            continue
        gv = normalise_amount(g_ob.threshold.value, g_ob.threshold.unit)
        xv = normalise_amount(x_ob.threshold.value, x_ob.threshold.unit)
        gc = canonicalise_comparator(g_ob.threshold.comparator)
        xc = canonicalise_comparator(x_ob.threshold.comparator)
        if gv == xv and gc == xc:
            thresh_num += 1
    thresh_rate = (thresh_num / all_gold_thresh_count) if all_gold_thresh_count > 0 else 1.0
    matched_thresh_rate = (thresh_num / matched_thresh_denom) if matched_thresh_denom > 0 else 1.0

    metrics = Metrics(
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
        threshold_exact_match=round(thresh_rate, 4),
        total_gold=len(gold),
        total_got=len(got),
        raw_prediction_count=len(got),
        evaluated_prediction_count=len(got),
        gold_count=len(gold),
        tp=tp,
        fp=fp,
        fn=fn,
        threshold_exact_match_numerator=thresh_num,
        threshold_exact_match_denominator=all_gold_thresh_count,
        matched_threshold_exact_match=round(matched_thresh_rate, 4),
        matched_threshold_denominator=matched_thresh_denom,
        matching_policy="one_to_one_by_clause_action_and_evidence_no_silent_dedup",
    )
    return metrics, matched_pairs, unmatched_predictions, unmatched_gold


def score_extraction(gold: list[Obligation], got: list[Obligation]) -> Metrics:
    """Compute micro precision, recall, F1 on obligations and exact-match rate on thresholds."""
    metrics, _, _, _ = score_extraction_with_details(gold, got)
    return metrics


def record_scoreboard(
    scoreboard_path: Path,
    run_id: str,
    component: str,
    metrics: Metrics,
) -> ScoreboardEntry:
    entry = ScoreboardEntry(
        run_id=run_id,
        component=component,
        metrics=metrics,
        recorded_at=datetime.now(UTC).isoformat(),
    )
    scoreboard_path.parent.mkdir(parents=True, exist_ok=True)
    with scoreboard_path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")
    return entry


class EvalRunArtifact(BaseModel):
    """Saved artifact for a genuine A1 evaluation run against regulatory source clauses."""

    run_id: str
    timestamp_utc: str
    model_id: str
    prompt_version: str
    execution_mode: str
    cache_hits: int
    external_calls: int
    source_hashes: dict[str, str]
    gold_dataset: str
    gold_verification_status: str
    overall_metrics: Metrics
    per_document_metrics: dict[str, Metrics]
    matched_pairs: list[dict] = []
    unmatched_predictions: list[dict] = []
    unmatched_gold: list[dict] = []
    raw_predictions: list[dict]


def evaluate_predictions_detailed(
    gold: list[Obligation],
    got: list[Obligation],
) -> tuple[Metrics, dict[str, Metrics]]:
    """Compute overall and per-document metrics for genuine predictions vs gold references."""
    overall = score_extraction(gold, got)
    doc_ids = sorted({g.document_id for g in gold} | {x.document_id for x in got})
    per_doc = {
        did: score_extraction(
            [g for g in gold if g.document_id == did],
            [x for x in got if x.document_id == did],
        )
        for did in doc_ids
    }
    return overall, per_doc
