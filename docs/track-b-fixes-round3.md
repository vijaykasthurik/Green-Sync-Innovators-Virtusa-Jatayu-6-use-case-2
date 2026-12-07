# Track B — Round 3 End-to-End Fixes Summary

Branch: `track-b/fix-round-3` (branched from `track-b/fix-round-2` at commit `4afd088`)

## 1. Fixes Implemented

### A. Extraction & Matching Accuracy (Track B)
1. **Layer 5 Policy Retrieval Topic Guard (`src/checks/c5_diff.py`, `src/orchestrator/pipeline.py`):**
   - Added `_DOMAIN_ALIASES`, `_normalise_domain_text()`, `_topic_tokens_from_text()`, `_topic_tokens()`, and `select_best_policy_hit()` in `src/checks/c5_diff.py`.
   - Updated `pipeline.py` to query `policy_index.search(..., k=5, kind=DocType.POLICY)` with subject + condition + quote and select the best aligned hit via `select_best_policy_hit()`, blocking cross-topic mismatches (e.g., collateral/PMEGP clauses pairing against `KVB-MSME-POLICY-2026::para-9::h` pre-payment charges).
2. **C3 Exception Disagreement & Layer 5 Visibility (`src/orchestrator/machine.py`, `src/agents/prompts/a1_extractor.md`, `src/agents/prompts/a2_blind_verifier.md`):**
   - Reduced `DEFAULT_CLAUSE_BATCH_SIZE` from `50` to `4` in `src/orchestrator/machine.py`.
   - Clarified Rule 3 in `a1_extractor.md` and `a2_blind_verifier.md` so exceptions are only attached from the same clause/obligation, preventing cross-clause exception leakage (such as `para-4-1::d` leaking into `para-4-1::a`).
3. **Paraphrase Conflict Normalisation (`src/checks/c5_diff.py`):**
   - Added domain alias folding (`micro and small enterprises` -> `mse`, `credit facility` / `advances` / `credit` -> `loan`, `pre-payment` / `foreclosure` -> `prepayment`, `charges` / `fees` / `penalties` -> `charge`, `borrowers` / `units` -> `borrower`) inside `_subjects_conflict_compatible()`, while guarding against cross-topic pre-payment vs collateral false positives.
4. **A1 Prompt Precision & Thresholds (`src/agents/prompts/a1_extractor.md`, `evaluation/held_out/rbi/benchmark_manifest.json`, `tests/eval/test_held_out_reproducibility.py`):**
   - Added strict comparator guidance (`>` for `exceeds` / `more than` / `above`, `<` for `below` / `less than`) in Rule 5, `prohibit` vs `require` and `report` vs `disclose` precision in Rule 4, and single-obligation guidance for multi-channel disclosures (`para-3-vi`) in Rule 2.
   - Updated `benchmark_manifest.json` (`a1_extractor.md@ed2369736e98`) and verified held-out evaluation via `scripts.run_held_out_a1_eval` (`held_out_eval_run.json`).

### B. Telemetry & Contract Completeness
1. **Fallback Reason & HTTP 429 Telemetry (`src/contracts/envelope.py`, `src/agents/client.py`, `scripts/track_b_e2e.py`, `storage/run_standalone_probes.py`):**
   - Added `fallback_reason: str | None = None` and `http_429_retries: int = 0` on `Usage`.
   - Counted HTTP 429 / `RateLimitError` retries inside `LLMClient`, persisted `fallback_reason` inside cached `Usage` records and restored `last_fallback_reason` on cache hits, and populated `operations.http_429_count` in `storage/run_standalone_probes.py` directly from `Usage.http_429_retries`.
2. **Direct Review Exposure on `ChangeIntent` (`src/agents/a6_gap_analyst.py`, `src/orchestrator/pipeline.py`, `storage/run_standalone_probes.py`):**
   - Added `human_review_required: bool = False` and `review_reasons: list[str]` directly to `ChangeIntent`, populated from `can_auto_pass()` and review factors (`has_ocr`, `is_scanned_doc`, `requires_review`, `low_confidence`, `applicability`).

### C. Operational Performance & Latency
- Added `timeout_seconds: float = 100.0` to `ModelConfig` (`src/agents/base.py`) and explicit slot bounds in `config/models.toml` (`timeout_seconds = 65.0` on `a1`, `a2`, `a3`, `a4`, `mid`; `timeout_seconds = 45.0` and `max_tokens = 2048` on `[a5]`), with `DEFAULT_CLAUSE_BATCH_SIZE = 4` (`src/orchestrator/machine.py`).

## 2. Before vs After Verification Metrics

### Held-Out Benchmark (`rbi_held_out_gold_v1`)
| Metric | Round 2 (`heldout-a1-20261207T055028Z`) | Round 3 (`heldout-a1-20261207T194726Z`) |
| --- | --- | --- |
| Prompt version | `a1_extractor.md@3558b245dea8` | `a1_extractor.md@ed2369736e98` |
| Precision | `0.8333` | `1.0` |
| Recall | `0.8333` | `1.0` |
| F1 | `0.8333` | `1.0` |
| Threshold exact match | `0.0` | `1.0` (`1/1`) |
| C1 grounded | `12 / 12` | `12 / 12` |

### Standalone 4-Document Verification (`D1`–`D4`)
| Metric | Round 2 (`standalone-r2-20261207T180158Z`) | Round 3 (`standalone-r2-20261207T200752Z`) |
| --- | --- | --- |
| D1 extracted / findings / intents / debates | `2 / 6 / 6 / 4` | `3 / 7 / 9 / 4` |
| D2 extracted / findings / intents / debates | `1 / 2 / 0 / 1` | `1 / 4 / 0 / 3` |
| D3 extracted / findings / intents / debates | `2 / 6 / 6 / 4` | `3 / 7 / 9 / 4` |
| D4 extracted / findings / intents / debates | `2 / 4 / 0 / 6` | `3 / 4 / 0 / 7` |
| D1/D3 Layer 5 targets (`ob-1`) | `KVB-MSME-POLICY-2026::para-9::h`, `RULE-MSE-PREPAY-01@v3` | `KVB-MSME-POLICY-2026::para-9::a`, `RULE-MSE-COLLATERAL-01@v7` |
| D3 `ChangeIntent` review flags | Not on `ChangeIntent` | `human_review_required=True`, `review_reasons=['has_ocr', 'is_scanned_doc']` |
| D1 `ChangeIntent` review flags | Not on `ChangeIntent` | `human_review_required=False`, `review_reasons=[]` |
| `operations.http_429_count` | `null` | `0` (aggregated from `Usage.http_429_retries`) |
| Offline run replay | `offline_run_completed=True`, `0` external calls | `offline_run_completed=True`, `0` external calls |

## 3. Regression Tests Added
- Added `tests/test_e2e/test_track_b_round3_fixes.py` (5 tests covering Layer 5 topic guard, paraphrase conflict alias matching & collateral guard, cached `fallback_reason` + 429 retry telemetry, `ChangeIntent.human_review_required`, and `a5` / `DEFAULT_CLAUSE_BATCH_SIZE` configuration).
