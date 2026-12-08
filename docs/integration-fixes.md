# Integrated System — Fix Round 1 Report

**Branch:** `integration/fix-round-1` (from `integration/track-a-b` @ `f5d3039`)  
**Policy on Prompts & `rbi_pdf_v2` (§7):** Zero `.md` system prompts were edited and `rbi_pdf_v2` was not re-scored.

---

## Summary of Code Changes & Tests

| Fix | What Changed | Files Modified / Created | Tests Covering It |
|---|---|---|---|
| **Fix 1** (Missed-obligation coverage detector) | Added non-LLM deterministic obligation-cue scanner `detect_obligation_language()` + `evaluate_clause_coverage()` emitting `CoverageReport` and `Escalation(kind="unknown_data", check_failed="C3_coverage")` after Layer 3 (including on technical halts). Filters structural drafting boilerplate (`shall be deleted/substituted/...`) and month `May`. | [`src/checks/c3_coverage.py`](../src/checks/c3_coverage.py), [`src/orchestrator/machine.py`](../src/orchestrator/machine.py), [`src/orchestrator/pipeline.py`](../src/orchestrator/pipeline.py), [`src/report/store.py`](../src/report/store.py), [`scripts/run_pipeline.py`](../scripts/run_pipeline.py) | `test_detect_obligation_language_cues_and_non_operative_boilerplate`, `test_coverage_detector_flags_missed_clause_in_orchestrator`, `test_coverage_clear_when_all_obligation_clauses_covered` |
| **Fix 2 & Fix 3** (Stable rule identity & 3-way comparison) | Kept Track A structural `clause_id`s intact for grounding; extended `RuleRecord` (`document_id`, `subject`, `keywords`), added `RuleResolution` and `resolve_rule_for_obligation()` resolving exact IDs first and then stable obligation topic/keyword/DSL alignment with cross-topic guards while failing closed (`not_compared_missing_rule`) when unmatched. Logged `AuditEvent(action="rule_resolution")` and `rule_resolution` per finding. | [`src/checks/c5_diff.py`](../src/checks/c5_diff.py), [`src/orchestrator/pipeline.py`](../src/orchestrator/pipeline.py), [`src/report/findings.py`](../src/report/findings.py), [`scripts/run_pipeline.py`](../scripts/run_pipeline.py), [`tests/fixtures/standalone/rule_repository.json`](../tests/fixtures/standalone/rule_repository.json) | `test_stable_rule_resolution_works_with_structural_track_a_ids`, `test_active_obligations_conflict_check_works_with_structural_clause_ids`, `test_rule_repository_ingestion_into_layer5` |
| **Fix 4.1** (`document_meta["subject"]` URL bug) | Filtered URLs (`www.`, `http`, `.org.in`/`.in`), department refs, and header boilerplate out of `extract_document_meta()`. `subject` now resolves to the circular title rather than `"www.rbi.org.in"`. | [`src/docintel/pack.py`](../src/docintel/pack.py) | `test_extract_document_meta_ignores_rbi_url_subject` |

- **Post-edit test verification:**
  - `ruff format --check` and `ruff check`: `All checks passed` across all 9 modified/created Fix Round 1 files.
  - `pytest` across [`tests/test_orchestrator/`](../tests/test_orchestrator/), [`tests/test_checks/`](../tests/test_checks/), [`tests/test_contracts/`](../tests/test_contracts/), [`tests/test_e2e/`](../tests/test_e2e/), [`tests/test_report/`](../tests/test_report/), and [`tests/test_knowledge/`](../tests/test_knowledge/): **`116 passed, 0 failed`**.
  - `pytest` across [`tests/test_docintel/test_seam_and_fixes.py`](../tests/test_docintel/test_seam_and_fixes.py) and [`tests/test_ingestion/`](../tests/test_ingestion/): **`27 passed, 0 failed`**.
  - `pytest` across [`tests/test_agents/`](../tests/test_agents/), [`tests/eval/`](../tests/eval/), and 11 fast [`tests/test_docintel/`](../tests/test_docintel/) modules: **`127 passed, 0 failed`**.
  - `pytest` across [`tests/test_docintel/test_api_and_pack.py`](../tests/test_docintel/test_api_and_pack.py): **`25 passed, 1 failed`** (`test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`, preserved pre-existing Track A baseline failure; `test_ocr.py` with the remaining 3 preserved Track A failures was unmodified since Stage 6).

---

## 1. Clause Coverage, Before and After Fix 1

> `clauses_with_language_no_obligation` is the count that turns silent misses into explicit human escalations.

| Real PDF Scope | Mode / Context | `total_clauses` | `clauses_with_obligations` | Before Fix 1 (`C3_coverage` flags) | After Fix 1 (`clauses_with_language_no_obligation`) | Notes |
|---|---|---:|---:|---:|---:|---|
| `rbi_msme_amendment_2026.pdf` (full) | CLI `fix_r1_real_policy.json` (`run-20261208T112852Z`) | 6 | 4 | 0 (no check) | **0** | All 4 rule clauses (`::a`, `::b`, `::c`, `::d`) yielded obligations; `preamble` has no obligation cues and `::3-...` contains only `"shall be substituted"` drafting text. |
| `rbi_ucb_credit_facilities_2026.pdf` (`rbi_pdf_v2` target subset) | Layer 3 extracted (`heldout-pdf-v2`) | 5 | 5 | 0 | **0** | All 5 target clauses produced grounded extractions (1 verified + 4 yielding disputed obligations). |
| `rbi_ucb_credit_facilities_2026.pdf` (full 16 clauses) | If Layer 3 covers only those 5 target clauses | 16 | 5 | 0 (silent) | **4** | Flags `::3-...`, `::iv` (Graduated Instalments), `::v`, and the 1,254-char `::c-...::iv` (Para 178). |
| `rbi_msme_master_direction_2026.pdf` (`rbi_pdf_v2` target subset) | After `A2` schema block (`heldout-pdf-v2` yielded `0`) | 2 | 0 | 0 (silent) | **1** | Flags `::5-institutional-arrangements::i--2` (`cues=['shall not', 'shall', 'are advised to', 'has to']`). Honest miss noted below on `2::i`. |
| `rbi_msme_master_direction_2026.pdf` (full 26 clauses) | After `A2` schema block (`0` obligations promoted) | 26 | 0 | 0 (silent) | **16** | Converts a silent failure across 16 substantive clauses into explicit `C3_coverage` alerts. |
| `rbi_prepayment_charges.pdf` (full 161 pages) | Live CLI `fix_r1_prepayment_conflicts.json` (`run-20261208T114820Z`) after `A1` halted (`349` HTTP 429s) | 987 | 0 | 0 (only 1 technical escalation) | **538** | Emitted 538 explicit `C3_coverage` escalations with page/bbox/trigger quotes (`escalations=539`, `audit_verified=True`). |

- **Known Fix 1 coverage boundary observed on `rbi_msme_master_direction_2026.pdf`:** Clause `::2-micro-small-and-medium-enterprises::i` (`"i) 20 per cent year-on-year growth in credit..."`) is a percentage-target list continuation whose governing verb (`"are advised to"`) resides in the parent clause `::2-micro-small-and-medium-enterprises`. Because `c3_coverage` inspects each uncovered clause's own text without an LLM, parent `::2-...` triggers (`['shall', 'is required to', 'are advised to']`) while child `::i` alone has zero modal cues.

---

## 2. Clause-ID Fragility Measurement (Fix 2 Point 4)

Measured by running `rbi_msme_amendment_2026.pdf` through Track A segmentation before and after altering **one phrase** in fragment 18 (`"3. The Amendment Directions modify the"` -> `"3. The Amendment Circular modify the"`):

- **5 of 8 clauses changed ID (`62.5%` breakage):**
  - `::preamble` -> `::preamble` (unchanged)
  - `::2` -> `::2` (unchanged)
  - `::3-the-amendment-directions-modify-the` -> **`::3-the-amendment-circular-modify-the-directions`** (changed)
  - `::3-the-amendment-directions-modify-the::a..d` (all 4 sub-clauses) -> **`::3-the-amendment-circular-modify-the-directions::a..d`** (all 4 changed)
  - `::4` -> `::4` (unchanged)

Any downstream rule or active obligation keyed strictly on `clause_id` breaks whenever heading prose shifts across RBI circular versions.

---

## 3. All Three Comparison Statuses & Conflict Check After Fix 3

Run executed end-to-end from real PDFs (`rbi_msme_amendment_2026.pdf` + 25-page `kvb_msme_policy.pdf` + `rule_repository.json` + `active_obligations.json`) -> [`storage/runs/fix_r1_real_policy.json`](../storage/runs/fix_r1_real_policy.json) (`trace_id=run-20261208T112852Z`, `audit_verified=True`, `blocked=False`, `c3_summary="Partial verification: 3 agreed, 1 escalated"`):

| Finding | Circular Clause | `circular_vs_policy_status` | `circular_vs_rule_status` | `policy_vs_rule_status` | Rule Resolution & Drift Outcome |
|---|---|---|---|---|---|
| `F-001` | `::3-...::a` (prohibit collateral <= ₹20L) | **`compared`** (`KVB::9-concessions-to-msmes::c`) | **`compared`** (`RULE-MSE-COLLATERAL-01`) | **`compared`** (**DRIFT DETECTED**) | Resolved via `obligation_semantic_match` (`['collateral', 'security']`); `policy_vs_rule_drift` emitted (`policy ₹20L` vs `rule ₹5L`, `risk_score=100`). |
| `F-002` | `::3-...::b` (permit dispense collateral <= ₹25L) | **`compared`** (`KVB::9-concessions-to-msmes::d`) | **`compared`** (`RULE-MSE-COLLATERAL-01`) | **`compared`** (**DRIFT DETECTED**) | Resolved via `obligation_semantic_match` (`['collateral', 'requirement']`); `policy_vs_rule_drift` emitted (`risk_score=95`). |
| `F-003` | `::3-...::c` (permit CGTMSE cover) | **`not_compared_missing_policy`** | **`not_compared_missing_rule`** | **`not_compared_missing_both`** | `unmatched`: correctly failed closed (`RULE-MSE-COLLATERAL-01` / `PREPAY-01` / `TAT-01` did not false-match CGTMSE). |
| `F-004` | `::3-...::d` (disputed gold/silver mandate) | `skipped` | `skipped` | `skipped` | Layer 3 C3 disagreement routed to Layer 4 debate (`conflicts=['Layer 3 A1 vs A2 disagreement exceeded retry ceiling']`). |
| `F-005` | `::3-...::d` (disputed effective date) | `skipped` | `skipped` | `skipped` | Same L3 dispute group. |
| `F-006` | `::3-...::d` (disputed voluntary pledge permit) | `skipped` | `skipped` | `skipped` | Same L3 dispute group. |

**Active obligations conflict check (`active_obligations.json`):** `check_conflicts()` already matches by domain-normalised subject + topic tokens (`_subjects_conflict_compatible`) rather than `clause_id`. On `rbi_msme_amendment_2026.pdf`, `conflicts_found=0` reflects a genuine domain non-conflict (`OBL-LEGACY-0042` covers pre-payment charges, not collateral). Verified independently in `test_active_obligations_conflict_check_works_with_structural_clause_ids` that `OBL-LEGACY-0042` (`RBI-2022-23-88::para-4`) fires conflict detection against structural Track A pre-payment clause IDs (`RBI-PREPAYMENT-2025-170-abc::para-3::a`). On the 161-page `rbi_prepayment_charges.pdf` live run, Layer 5 was not reached because Layer 3 halted at `A1` schema failure after 349 HTTP 429 retries (`blocked=True`).

---

## 4. Fix 4 Diagnosis — Why `rbi_pdf_v2` Disputed 7 of 8 and Blocked on MSME Master Direction (No Prompt Edited)

**No `.md` prompts were altered.** Inspecting `storage/audit/heldout-pdf-v2-20261208T094526Z.db` and re-examining the 5 `RBI-UCB` target clauses with cached A1/A2 outputs revealed **two distinct root causes — neither is primarily a prompt defect:**

### A. Batch Size & Schema Rejection Wiped Out `RBI-MSME-MASTER-DIRECTION-2026`
- `rbi_msme_master_direction_2026.pdf` (`26` clauses) feeds A1 up to **`8,634` chars** per 4-clause batch and feeds A2 (target + neighbours) up to **`10,421` chars** per batch (even 2-clause batch 7 is `10,140` chars, because clause `5::i--2` packs sub-items `(i)-(iv)` totaling `1,135` chars plus large neighbours).
- On `heldout-pdf-v2-20261208T094526Z.db` event `[87]`, A2 (`BLOCKED`) returned a bare JSON list `[{...}]` instead of `{"obligations": [...]}`, failing Pydantic validation `_RawExtractionResponse` after retry and causing `run_layer3()` to return early before promoting or disputing ANY obligation from MSME Master Direction (`0/6` MSME gold items extracted).

### B. All 8 UCB Extractions Were Identical Quotes, Yet C3 Refused to Pair 5 of 8 on Pass 1
In `rbi_ucb_credit_facilities_2026.pdf`, A1 and A2 extracted the **exact same 8 verbatim quotes, exact same `clause_id`, exact same `action`, and exact same `threshold`**. Yet C3 first-pass `compare()` matched only **3/8** (`[1]`, `[4]`, `[5]`) and rejected pairing **5/8** (`only_in_a1=[0, 2, 3, 6, 7]`, `only_in_a2=[0, 2, 3, 6, 7]`):

| UCB Item | Clause | Action & Quote Agreement | A1 `subject` / `condition` | A2 `subject` / `condition` | Why C3 Rejected Pairing (Dispute Pattern) |
|---|---|---|---|---|---|
| `[0]` | `housing-loan::ii` | `prohibit`, `<= 20 years`, identical quote | `Tenor of housing loans, including any moratorium period` / `Tier 1 and Tier 2 UCBs` | `Tier 1 and Tier 2 UCBs (housing loans)` / `tenor of housing loans including any moratorium period` | **Subject/condition inversion + `_ACTOR_SUBJECT_RE` miss:** `_is_actor_subject('Tier 1 and Tier 2 UCBs (housing loans)') == False` (`both_specific=True`, `s_sim`/`s_tok < 0.35`) -> returned `None`. |
| `[1]` | `housing-loan::ii` | `permit`, `<= 24 months`, identical quote | `Moratorium period in housing loans` | `Moratorium period in housing loans` | Matched Pass 1 (`agreed`), later destabilized on C3 retry loop when unresolved hints re-prompted A1/A2. |
| `[2]` | `housing-loan::2` | `permit`, `None`, identical quote | `Determination of the tenor of housing loans... under Board-approved policies` / `Tier 3 and Tier 4 UCBs` | `Tier 3 and Tier 4 UCBs` / `as per their Board-approved policies` | **Subject/condition inversion + regex gap:** `_ACTOR_SUBJECT_RE` matches `Tier X or Tier Y UCB`, NOT `Tier 3 and Tier 4 UCBs` -> `s_tok = 0.0` -> returned `None`. |
| `[3]` | `housing-loan::3` | `require`, `None`, identical quote | `Risk management and pricing strategies for housing loans specified in the credit policy of a UCB` | `The credit policy of a UCB (housing loans)` | **Regulated-topic vs container-policy phrasing:** `s_tok = 0.20 < 0.35`, `s_sim < 0.45` -> returned `None`. |
| `[4]` | `housing-loan::4` | `permit`, `None`, identical quote | `Moratorium in housing loans` | `Moratorium (housing loans)` | Matched Pass 1 (`agreed`); drifted in subsequent retry rounds when re-prompted with batch hints. |
| `[5]` | `housing-loan::4` | `prohibit`, `None`, identical quote | `Moratorium in loans for acquisition of completed houses` | `Moratorium in loans for acquisition of completed houses` | **The 1 verified prediction (`agree` held across retries).** |
| `[6]` | `deposits::ii` | `require`, `None`, identical quote | `Board-approved policy on granting credit facilities against deposits...` | `A UCB` / `granting credit facilities against deposits` | **Actor regex missing leading article:** `_ACTOR_SUBJECT_RE` lacked `A ` prefix so `_is_actor_subject('A UCB') == False` -> `s_tok = 0.0` -> returned `None`. |
| `[7]` | `deposits::ii` | `prohibit`, `None`, identical quote | `Sanction of credit facilities against fixed deposit / term deposit receipts of other banks` | `A UCB` / `credit facility against fixed deposit / term deposit receipts of other banks` | **Same `_is_actor_subject('A UCB') == False` miss** -> returned `None`. |

**Diagnosis Conclusion (stopping here per §5 / §7):** The 7 UCB disputes were **one repeated structural failure in `c3_comparator` (`subject` phrasing + `_ACTOR_SUBJECT_RE` gaps) compounded by C3 retry churn** even though A1 and A2 extracted identical verbatim quotes, actions, and thresholds; and the 6 MSME misses stemmed from an **A2 JSON array schema rejection** (`_RawExtractionResponse`) on dense multi-item batches (`>10k` chars). No prompt change is warranted for C3 pairing (`client.py` list-wrapping / `_ACTOR_SUBJECT_RE` + cross-field `subject+condition` token overlap in `c3_comparator` can fix this structurally in a next round after approval, without touching any prompt). Also `document_meta["subject"]` (URL bug) is already fixed.

---

## 5. Smaller Audits (§6)

### 6.1 OCR `confidence` Proxy Audit (`src/`)
Searched all `confidence`, `min_confidence`, `has_ocr`, and `1.0` checks across `src/`:
- `src/contracts/fragment.py`: Uses `SourceKind` (`NATIVE` enforces `1.0` & `ocr_engine is None`; `OCR` allows `[0.0, 1.0]` & non-empty `ocr_engine`).
- `src/contracts/clause.py`, `src/checks/c4_applicability.py`, `src/orchestrator/machine.py`, `src/orchestrator/pipeline.py`, `src/report/findings.py`, `src/report/risk.py`: Every gate and `source="OCR" if ... else "NATIVE"` branch reads **`has_ocr` / `clause.has_ocr` / `is_scanned_doc` / `needs_human_review`**.
- `src/orchestrator/pipeline.py:506` checks `ob.min_confidence < 0.85` only to append diagnostic string `low_confidence:...` alongside `has_ocr`.
- **Result:** **Zero modules in `src/` infer `NATIVE` from `confidence == 1.0` or `OCR` from `confidence < 1.0`.** (`confidence == 1.0` / `0.9958` from RapidOCR remains uncalibrated engine telemetry, not a probability.)

### 6.2 Policy Retrieval Pre-Filter & `KVB::9-concessions-to-msmes::c`
- **Confirmed:** Round 3's `select_best_policy_hit()` topic guard (`src/checks/c5_diff.py:417`) **is still in the path** (`src/orchestrator/pipeline.py:435`), and `KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::c` **is KVB's genuine collateral clause**:
  > *"c) It is mandated not to accept collateral security for exposure up to Rs.20 lakh extended to units in the MSE sector. Collateral-free loan is provided up to Rs.20 lakh to all enterprises financed under the Prime Minister Employment Generation Programme (PMEGP)..."*
- **Why `action=require` appeared in `policy_forms`:** Clause `9(c)` bundles two distinct mandates (MSE collateral prohibition + PMEGP collateral-free loan requirement) inside one clause, while `extract_policy_forms()` (`src/knowledge/loader.py:126`) stores only `forms.setdefault(cid, ...)` (the first extracted item) AND `scripts/run_pipeline.py` pre-filters policies `>16` clauses via top-4 per circular clause from `HybridIndex`. If a circular touches multiple obligations in a multi-sentence policy clause or `HybridIndex` misses a policy clause outside `k=4`, `policy_forms` reflects that subset rather than the full 117-clause document.

### 6.3 HTTP 429 Telemetry Observed Live
- `http_429_count` moved from `1` (`stage6_rbi_amendment_bare.json`) -> `0` (`fix_r1_real_policy.json`, aided by cache hits) -> **`349`** on the 161-page `rbi_prepayment_charges.pdf` run (`run-20261208T114820Z`, `2870108.34 ms` / ~47.8 min total under a single 35 RPM key before `A1` failed schema validation).

---

## 6. What Is Still Not Demonstrated & Honest Compliance-Readiness Answer

### What Remains Undemonstrated
1. **Closed unseen extraction recall:** Unseen `rbi_pdf_v2` metrics remain **`verified_only` Recall `0.0714` (`1/14`)** and **`verified_plus_disputed` Recall `0.5714` (`8/14`), Precision `1.0000` (`8/8`)**, with `1` of `2` target MSME Master Direction clauses still unflagged by `C3_coverage` (`2::i` inherits its verb from parent heading `2`).
2. **Structural C3 & A2 schema fixes:** Applying `c3_comparator` subject/actor alignment and `LLMClient` array-wrapping fixes was intentionally deferred per §5/§7 until after diagnosis approval; live consensus recall on unseen dense circulars is not yet fixed.
3. **Full live 3-way run on a large Master Direction (`>100` pages):** On the 161-page `rbi_prepayment_charges.pdf` (`987` clauses), `A1` failed schema validation after `349` HTTP 429 retries (`~47.8` min), halting before Layer 4/5 (`C5`/`active_obligations`).
4. **Policy multi-obligation preservation (`extract_policy_forms` `setdefault`)**: Multi-rule policy clauses like KVB `9(c)` lose secondary obligations under one-form-per-`clause_id` indexing.
5. **Four pre-existing Track A baseline tests** (`Final B1/C5` architectural shift) remain failing as preserved in `docs/integration.md`.

### Plain Answer: Is This System Fit to Put a Regulatory Change in Front of a Compliance Officer?
**Partially — yes as a gated, evidence-linked review workbench for short/medium RBI circulars, NOT yet for autonomous compliance sign-off or unattended full-Master-Direction ingestion.**

What I would tell a Compliance Officer today:
- **What you can trust:** Every extracted finding is backed by exact substring quotes (`C1`), immutable `(page, bbox)` PDF highlights, explicit track-A OCR/lexical/failed-page review gates (`can_auto_pass()`), auditable SHA-256 logs, non-executable `ChangeIntent` proposals, and real 3-way circular/policy/rule diffs (`F-001`/`F-002` DRIFT vs fail-closed `not_compared_missing_rule` on `F-003`). Precision across extracted items on unseen PDFs was `1.0` (`8/8`) — it did not hallucinate false obligations.
- **What it still cannot do reliably:**
  1. **Guarantee silent completeness on dense directions:** It missed 6 of 14 unseen obligations (A2 crashed on dense >10k-char batches), and while Fix 1 now surfaces missed clauses containing explicit modals (`538` flagged on the 161-page circular, `16/26` on MSME MD), sub-clauses that inherit their modal verb from a parent heading (`2::i` percentage list items) can still go unflagged.
  2. **Achieve low-friction verified consensus on dense multi-sentence prose:** 7 of 8 valid UCB extractions routed to human `disputed` review because C3 fails to pair identical quotes when A1 and A2 split topic vs actor differently.
  3. **Scale cleanly to 160-page circulars without multi-key quota or batch throttling**, or preserve multiple obligations within one policy sub-clause (`KVB 9(c)`) without splitting policy forms by obligation rather than single `clause_id`.
