# A1 Benchmark Leakage Audit

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Component:** `A1Extractor` (`src/agents/a1_extractor.py`, `src/agents/prompts/a1_extractor.md`)  
**Audit Date:** 2026-12-07  
**Evaluator:** `tests/eval/run.py` (`matching_policy = "one_to_one_by_clause_action_and_evidence_no_silent_dedup"`)

---

## 1. Executive Finding

The existing 14-obligation RBI benchmark (`tests/fixtures/gold/real_provenance_manifest.json`) achieved **100%** (`TP=14, FP=0, FN=0`, `Precision=1.0000`, `Recall=1.0000`, `F1=1.0000`, `Threshold Exact-Match=5/5`) on run `b10-real-a1-20261206T154942Z` with `a1_extractor.md@3558b245dea8`.

**Benchmark Credibility Assessment:** That `100%` result is an **in-sample, prompt-tuned score**, not an independent measure of out-of-sample generalization. Between the original baseline and the final run, the prompt, input scoping, gold set, deterministic post-processing, and evaluator normalization were iteratively modified after inspecting failures on those exact 3 RBI circulars and 14 gold records.

---

## 2. Complete Recorded Run History (`tests/fixtures/gold/scoreboard.jsonl`)

| # | Run ID | Mode / Notes | Gold | Got | TP | FP | FN | Precision | Recall | F1 | Threshold Exact-Match |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | `b10-real-a1-20261206T131930Z` | Original `LIVE_Service B` (`a1_extractor.md@861f7736e617`, silent-dedup scorer) | 12 | 28 | — | — | — | 0.7143 | 0.8333 | 0.7692 | 0.4000 (2/5) |
| 2 | `b10-real-a1-20261206T132503Z` | `CACHE_HIT` (removed silent deduplication; 1-to-1 `(clause_id, action)`) | 12 | 28 | 10 | 18 | 2 | 0.3571 | 0.8333 | 0.5000 | 0.4000 (2/5) |
| 3 | `b10-real-a1-20261206T135949Z` | Multi-sentence paragraph benchmark (`denom=4`) | 12 | 28 | 10 | 18 | 2 | 0.3571 | 0.8333 | 0.5000 | 0.5000 (2/4) |
| 4 | `b10-real-a1-20261206T140736Z` | Multi-sentence paragraph benchmark | 12 | 28 | 10 | 18 | 2 | 0.3571 | 0.8333 | 0.5000 | 0.5000 (2/4) |
| 5 | `b10-real-a1-20261206T140950Z` | Multi-sentence paragraph baseline (pre-scoping) | 12 | 28 | 10 | 18 | 2 | 0.3571 | 0.8333 | 0.5000 | 0.5000 (2/4) |
| 6 | `b10-real-a1-20261206T143657Z` | `LIVE_Service B` (scoped 12-sentence benchmark + evidence-ranked matcher + prompt update) | 12 | 14 | 12 | 2 | 0 | 0.8571 | 1.0000 | 0.9231 | 0.7500 (3/4) |
| 7 | `b10-real-a1-20261206T151232Z` | `CACHE_HIT` (`14` approved gold records: added `real-gold-13`, `real-gold-14`) | 14 | 14 | 14 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 0.6000 (3/5) |
| 8 | `b10-real-a1-20261206T151639Z` | `CACHE_HIT` (comparator alias canonicalisation `exact` ↔ `==`) | 14 | 14 | 14 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 0.8000 (4/5) |
| 9 | `b10-real-a1-20261206T152235Z` | `LIVE_Service B` (`a1_extractor.md@5f0597193fc4`; lakh/crore fix for `real-gold-11`) | 14 | 13 | 13 | 0 | 1 | 1.0000 | 0.9286 | 0.9630 | 0.7500 (3/4) |
| 10 | `b10-real-a1-20261206T153215Z` | `LIVE_Service B` (`a1_extractor.md@4e18d74bea7c`; `< 7 days` branch + `==` rate + strict denom) | 14 | 16 | 14 | 2 | 0 | 0.8750 | 1.0000 | 0.9333 | 1.0000 (5/5) |
| 11 | `b10-real-a1-20261206T154942Z` | **Final Tuned `LIVE_Service B`** (`a1_extractor.md@3558b245dea8`; compound-duty & subject fix) | 14 | 14 | 14 | 0 | 0 | **1.0000** | **1.0000** | **1.0000** | **1.0000 (5/5)** |

---

## 3. Specific Changes Made After Inspecting Gold-Set Failures

1. **Benchmark Scoping & Gold Completeness (`140950Z` → `143657Z` → `151232Z`):**
   - Multi-sentence paragraphs in `real_benchmark_clauses.json` were narrowed to scoped target sentences matching the gold set (`28` predictions → `14` predictions).
   - Two missing obligations in `RBI/2024-25/18::para-5` (`real-gold-13` unique proposal number; `real-gold-14` `< 7 days` 1-working-day validity) were added to `real_provenance_manifest.json` and human-approved.
2. **`real-gold-11` — Indian Currency Magnitude Fix (`151639Z` → `152235Z`):**
   - A1 extracted `500,000 INR` instead of `5,000,000 INR` for `"₹50 lakh"`.
   - Added explicit lakh/crore conversion examples in `src/agents/prompts/a1_extractor.md` and deterministic `normalise_indian_threshold()` in `src/agents/a1_extractor.py`.
3. **`real-gold-14` & `real-gold-03` — Branch & Comparator Rules (`152235Z` → `153215Z`):**
   - `real-gold-14` (`< 7 days` 1-working-day branch) was omitted in `152235Z`; Rule 2 in `a1_extractor.md@4e18d74bea7c` was updated to require extracting every distinct tenor/condition branch.
   - `real-gold-03` (`"at the rate of ₹5,000/- for each day"`) had comparator `<=` instead of `==`; Rule 5 was updated with explicit comparator wording examples (`"at the rate of ₹5,000"`, `"₹5,000 for each day"` → `==`).
4. **Over-Splitting & Subject Precision (`153215Z` → `154942Z`):**
   - Two remaining false positives (`RBI-2023-24-60::para-2` split into release + remove; `RBI-2024-25-18::para-7` emitted both `require` and `disclose`) were inspected and used to refine Rule 2 and schema `subject` guidance in `a1_extractor.md@3558b245dea8`.

---

## 4. Evaluation & Comparator Normalization Audit

- **Contract (`src/contracts/obligation.py`):**
  `ThresholdSpec.comparator` permits `Literal["<", "<=", ">", ">=", "==", "!=", "max", "min", "exact"] = "=="`.
- **Evaluator Canonicalisation (`tests/eval/run.py`):**
  `_COMPARATOR_ALIASES = {"exact": "==", "max": "<=", "min": ">="}`.
  - `exact` ↔ `==`: Semantically valid (both denote exact equality).
  - `max` ↔ `<=`: Semantically valid (both denote an upper bound / at most).
  - `min` ↔ `>=`: Semantically valid (both denote a lower bound / at least).
  - Raw model predictions and comparators are preserved verbatim in `raw_predictions` and `matched_pairs`; canonicalisation is deterministic and applied only during threshold scoring.
- **Strict vs Contract-Normalized Reporting:** For held-out evaluation, both strict comparator match (no alias mapping) and contract-normalized match (`canonicalise_comparator`) will be reported without adding any new aliases.

---

## 5. Conclusion

Because all 14 gold records across `RBI/2023-24/60`, `RBI/2024-25/18`, and `RBI/2025-26/64` were directly inspected to guide prompt edits, post-processing, and benchmark scoping, the `100%` score on `b10-real-a1-20261206T154942Z` must be reported strictly as an **in-sample, prompt-tuned result**. An independent held-out evaluation on previously unseen RBI circulars with frozen prompt and evaluator inputs is required to measure genuine generalization.
