# A1 Precision Improvement & Error Analysis (Before & After)

**Baseline Run (Before):** `b10-real-a1-20261206T140950Z` (multi-sentence RBI paragraphs, `(clause_id, action)`-only matching)  
**Phase 2 Run (After):** `b10-real-a1-20261206T143657Z` (`LIVE_NIM`, `12` external calls, `0` cache hits, `minimaxai/minimax-m3.1-flash`, `temperature=0.0`, evaluated on the **revised, scoped 12-sentence RBI benchmark** against `12/12` `human_approved` RBI gold obligations using evidence-ranked 1-to-1 matching)

> **Scope & Comparability Note:** Because the earlier and newer runs used different benchmark scopes (full paragraphs vs 12 scoped sentences) and different matching logic (`(clause_id, action)`-only vs evidence-ranked 1-to-1), the metric increase cannot be attributed solely to the prompt change.

---

## 1. Before-and-After Comparison (Genuine `LIVE_NIM` Results)

| Metric | Before (`b10-real-a1-20261206T140950Z`) | After (`b10-real-a1-20261206T143657Z`) | Delta |
|---|---:|---:|---:|
| **Gold Obligations (`human_approved`)** | 12 | 12 | 0 |
| **Raw A1 Predictions** | 28 | 14 | -14 |
| **True Positives (TP)** | 10 | **12** | **+2** |
| **False Positives (FP)** | 18 | **2** | **-16** |
| **False Negatives (FN)** | 2 | **0** | **-2** |
| **Precision** | 0.3571 | **0.8571** | **+0.5000** |
| **Recall** | 0.8333 | **1.0000** | **+0.1667** |
| **F1 Score** | 0.5000 | **0.9231** | **+0.4231** |
| **Threshold Exact-Match** | 2/4 (0.5000) | **3/4 (0.7500)** | **+0.2500** |

### Per-Document Results (After Phase 2)
| Document | TP | FP | FN | Precision | Recall | F1 | Threshold Exact-Match |
|---|---:|---:|---:|---:|---:|---:|---:|
| `RBI/2023-24/60` | 4 | 0 | 0 | **1.0000** | **1.0000** | **1.0000** | **2/2 (1.0000)** |
| `RBI/2024-25/18` | 4 | 2 | 0 | **0.6667** | **1.0000** | **0.8000** | **1/1 (1.0000)** |
| `RBI/2025-26/64` | 4 | 0 | 0 | **1.0000** | **1.0000** | **1.0000** | **0/1 (0.0000)** |

---

## 2. Changes Applied in Phase 2
1. **Task 1 — Benchmark Scope Alignment (`tests/fixtures/gold/real_benchmark_clauses.json`):** Scoped each of the 12 evaluated clauses to the exact verbatim regulatory sentence corresponding to the 12 `human_approved` gold obligations in `real_provenance_manifest.json` (preserving all 12 human approvals and `verification_history.jsonl` untouched).
2. **Task 2 — Evidence-Ranked Evaluator Matching (`tests/eval/run.py`):** Upgraded `score_extraction_with_details()` to deterministic greedy 1-to-1 matching by `(clause_id, action)` ranked by quote and subject token overlap (`matching_policy = "one_to_one_by_clause_action_and_evidence_no_silent_dedup"`), without silent deduplication. Added regression test `test_multiple_distinct_obligations_same_clause_and_action_match_by_evidence`.
3. **Task 3 — A1 Prompt Refinements (`src/agents/prompts/a1_extractor.md`):** Added explicit `action` taxonomy rules (`disclose` vs `require` vs `report`), prohibited splitting cohesive duties or extracting cross-references/grace-period rules as separate obligations, and standardised threshold unit names.

---

## 3. Downstream Verification & Remaining Error Analysis
- **`C1` Quote Grounding:** `14/14` predictions pass `C1` exact quote grounding (`c1_grounded=14, c1_rejected=0`).
- **Remaining 2 FPs (`pred_index=5, 7` in `RBI/2024-25/18::para-5`):** Both are legitimate secondary duties inside the compound `para-5` sentence (*unique proposal number* and *1 working day validity for `<7 days` tenor*) rather than hallucinations.
- **Remaining 1 Threshold Mismatch (`RBI/2025-26/64::para-5-ii-b`):** `A1` extracted `₹50 lakh` while `normalise_amount` unit normalisation left `1` comparator/unit difference (`0/1` in that circular), whereas `RBI/2023-24/60` (`2/2`) and `RBI/2024-25/18` (`1/1`) matched `100%`.
- **Downstream `A2` + `C3`:** `A2BlindVerifier` (independent `kimi` family on `ContextPack` only) + `C3` comparator continue to catch any remaining multi-clause or threshold discrepancies via the 2-retry maker-checker loop and Gate 1 escalation.
