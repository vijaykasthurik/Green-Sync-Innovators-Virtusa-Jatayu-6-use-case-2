# Integrated System — Verification Report (`20261208T203900Z`)

**Branch:** `integration/provider-chain` (branched from `integration/fix-round-1` @ `63fe8a3`)  
**Held-Out Evaluation Run ID:** `heldout-pdf-v2-20261208T203900Z`  
**Rules Verified:** Zero fixture registries used in any pipeline/evaluation run; zero code or prompt edits made during or after the verification runs; zero `.md` prompt files edited; `rbi_pdf_v2` scored once (`use_cache=False`).

> [!IMPORTANT]
> **Independence & Maker-Checker Honesty Notice (`a1_a2_same_family: true`, `a3_a4_same_family: true`)**  
> OpenTyphoon serves one chat model (`typhoon-v2.5-30b-a3b-instruct`). `a1`/`a2` maker-checker and `a3`/`a4` debate run on the same model family. Independent verification is reduced to prompt-level separation only. Agreement between `a1` and `a2` (`agreement_implies_independent_confirmation: false`) is prompt-level consistency only and is **no longer evidence of independent confirmation**.

---

## Table 1 — Coverage, Per Document (`§1`, `§2`)

| Doc | PDF | Run Trace / Role | Clauses in Registry | Clauses With Obligations | Clauses Flagged Uncovered (`uncovered_with_lang`) | Escalations Raised |
|---|---|---|---|---|---|---|
| **R1** | `rbi_msme_amendment_2026.pdf` | `run-20261208T201321Z` (main circular, paired with R4) | `6` | `4` | `0` | `1` (`disagreement`) |
| **R2** | `rbi_ucb_credit_facilities_2026.pdf` | `run-20261208T202017Z` (inapplicable UCB circular) | `16` | `6` | `3` | `4` (`1` disagreement + `3` coverage) |
| **R3** | `rbi_msme_amendment_2026_scanned.pdf` | `run-20261208T202304Z` (scanned OCR path, `blocked=True`) | `8` | `0` | `5` | `6` (`1` technical A1 schema + `5` coverage) |
| **R4** | `kvb_msme_policy.pdf` (25 pp) | Policy store in `R1+R4` (`load_policy` + `HybridIndex`; 19 candidates extracted by `extract_policy_forms`) | `117` | `N/A` *(policy store)* | `N/A` *(policy store)* | `1` Track A OCR/lexical review flag (page 25) |
| **R5** | `rbi_msme_master_direction_2026.pdf` (15 pp) | `run-20261208T202946Z` (standalone parent direction, `blocked=True`) | `26` | `0` | `16` | `17` (`1` technical A1 schema + `16` coverage) |
| **`rbi_pdf_v2`** | Subset (`R2` 5 target + `R5` 2 target) | `heldout-pdf-v2-20261208T203900Z` | `7` (`5`+`2`) | `7` (`5`+`2`) | `0` (`0`+`0`) | `2` (`disagreement`: `R2` + `R5`) |

*(Note: On `p63_cold_run1` of `R1` alone, `A1` also halted on `'advise'`, yielding `6 / 0 / 4` and `5` escalations; `p63_cold_run2` extracted `6 / 4 / 0` with `1` escalation, matching `R1+R4`.)*

### Flagged Uncovered Clauses (Every One Quoted)

- **R2 (`3` flagged):**
  1. `RBI-UCB-CREDIT-FACILITIES-2026-1acf465a::3-the-amendment-directions-modifies-the` (`['shall']`): `"In ‘Chapter VIII – Housing Finance’ of the Directions, the following modifications shall be effected:-"`
  2. `RBI-UCB-CREDIT-FACILITIES-2026-1acf465a::i-tenor-of-and-moratorium-on-housing-loan::iv` (`['shall']`): `"“Graduated Instalments” shall be deleted and paragraph 118 shall be a part of Section I."`
  3. `RBI-UCB-CREDIT-FACILITIES-2026-1acf465a::i-tenor-of-and-moratorium-on-housing-loan::v` (`['shall']`): `"In ‘Chapter X - Loans Against Financial Assets’ of the Directions, the following modifications shall be effected:-"`
- **R3 (`5` flagged after `A1` halted on `'advise'`):**
  1. `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::a` (`['are mandated']`): `"(a) Banks are mandated not to accept collateral security in the case of loans up to R20 lakh extended to units in the MSE sector."`
  2. `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::b` (`['may']`): `"(b) Banks may, on the basis of good track record and financial position of the MSE units, increase the limit to dispense with the collateral requirement for loans up to R25 lakh as per their internal policy."`
  3. `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::c` (`['may']`): `"(c) Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable."`
  4. `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::d` (`['shall']`): `"Paragraph 6.5 shall stand deleted."`
  5. `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::4` (`['shall']`): `"The above amendment shall come into force for all loans to MSE borrowers sanctioned or renewed on or after April 01, 2026."`
- **R5 (`16` flagged after `A1` halted on `'identify'` / `'implement'`):**
  1. `...::preamble::b` (`['shall']`): `"b) These Directions shall come into effect on the day they are placed on the official website of the Reserve Bank of India."`
  2. `...::2-micro-small-and-medium-enterprises` (`['shall', 'is required to', 'are advised to']`): `"1364 (E) dated March 21, 2025, an enterprise shall be classified as a micro, small or medium enterprise on the basis of the following criteria viz., i."`
  3. `...::4-common-guidelines-instructions-for-lending::a` (`['are mandated']`): `"(a) Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh extended to units in the MSE sector."`
  4. `...::4-common-guidelines-instructions-for-lending::b` (`['may']`): `"(b) Banks may, on the basis of good track record and financial position of the MSE units, increase the limit to dispense with the collateral requirement for loans up to ₹25 lakh as per their internal policy."`
  5. `...::4-common-guidelines-instructions-for-lending::c` (`['may']`): `"(c) Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable."`
  6. `...::4-common-guidelines-instructions-for-lending::d` (`['shall', 'may']`): `"4.3 General Credit Card (GCC) Facility Banks which are eligible to issue credit cards under the Master Direction -Credit Card and Debit card- Issuance and Conduct Directions, dated April 21, 2022 (as updated from time to time), may issue Ge..."`
  7. `...::4-common-guidelines-instructions-for-lending::i` (`['shall not', 'shall']`): `"iv) Timeline for credit decisions for loans up to ₹25 lakh to units in the MSE borrowers shall not be more than 14 working days."`
  8. `...::4-common-guidelines-instructions-for-lending::i--2` (`['are advised to']`): `"i) Banks are advised to follow the guidelines/instructions on debt restructuring pertaining to MSMEs contained in the ‘Master Circular - Prudential norms on Income Recognition, Asset Classification and Provisioning pertaining to Advances’ a..."`
  9. `...::4-common-guidelines-instructions-for-lending::b--2` (`['may']`): `"They may allow reasonable time to the borrowers to submit the application and also make payment of the dues in order to extend the benefits of the scheme to eligible borrowers."`
  10. `...::4-common-guidelines-instructions-for-lending::i--3` (`['shall', 'should', 'may']`): `"i) Before a loan account of an MSME turns into a Non-Performing Asset (NPA), banks or creditors should identify incipient stress in the account by creating three sub- categories under the Special Mention Account (SMA) category as given in t..."`
  11. `...::4-common-guidelines-instructions-for-lending::i--4` (`['shall']`): `"i) Credit Proposal Tracking System (CPTS): Banks shall put in place a CPTS/ equivalent tracking mechanism to facilitate central registration and a system of e- tracking of all MSME loan applications."`
  12. `...::4-common-guidelines-instructions-for-lending::v` (`['shall', 'should']`): `"v) Comprehensive Performance MIS: Banks shall implement a system-driven comprehensive performance management information system (MIS) at branches and supervisory levels (region, zone, head office)."`
  13. `...::5-institutional-arrangements` (`['shall', 'are advised to', 'should', 'may']`): `"Institutional arrangements 5.1 Specialised MSME branches Public sector banks are advised to open at least one specialised branch in each district."`
  14. `...::5-institutional-arrangements::i` (`['banks shall ensure', 'shall']`): `"i) The lead bank of a district shall promote ‘credit-linkage’ in all clusters located within the district."`
  15. `...::5-institutional-arrangements::i--2` (`['shall not', 'shall', 'are advised to', 'has to']`): `"i) The buyer has to make payment to the supplier on or before the date agreed upon between him and the supplier in writing or, in case of no agreement, before the appointed day."`
  16. `...::6-committees-on-flow-of-credit-to-mse-sector` (`['may']`): `"Committees on flow of Credit to MSE sector Scheduled Commercial Banks may be guided by the contents of the following circulars while extending credit to MSE sector: 6.1 Report of the Committee to Examine the Adequacy of Institutional Credit"`

### Coverage vs `rbi_pdf_v2` Gold Set
- **Within `rbi_pdf_v2` (`heldout-pdf-v2-20261208T203900Z`):** `7/7` target clauses produced at least one obligation (`flagged_clauses = []`).
  - `verified_only` missed gold obligations in flagged clauses: **`0/10`** (all `10` unverified/missed obligations lay in clauses where either `A1` extracted a subset or `A2` disputed an already-extracted clause).
  - `verified_plus_disputed` missed gold obligations in flagged clauses: **`0/2`** (`rbi-pdf-v2-5` sits inside `R2::i::4` where `prohibit` was already extracted; `rbi-pdf-v2-13` sits inside `R5::5::i--2` where 5 `require`/`report` obligations were extracted).
- **Across full standalone `R5` (`provider_r5_msme_md.json`):** `C3_coverage` flagged **`3/6` `R5` gold obligations (`rbi-pdf-v2-12, 13, 14` in `::5-institutional-arrangements::i--2`)**, while **`rbi-pdf-v2-9, 10, 11` (`::2-micro-small-and-medium-enterprises::i`) remained unflagged (`0/3`)** even at `0` extracted obligations because Track A segmented the lead-in `"are advised to achieve..."` into the parent `::2-micro-small-and-medium-enterprises` clause (which WAS flagged), leaving sub-clause `::i` containing only `"i) 20 per cent year-on-year growth in credit to micro and small enterprises, ii) 10 per cent annual growth... iii) 60 per cent..."` with zero modal cues (`shall/should/may/must/advised/mandated`).

---

## Table 2 — Three Comparisons, Per Document and Finding (`§4`)

| Doc | Finding ID | Clause ID | `circular_vs_policy` (status / ran / found_any / count) | `circular_vs_rule` (status / ran / found_any / count) | `policy_vs_rule` (status / ran / found_any / count) |
|---|---|---|---|---|---|
| **`R1+R4`** | `F-001` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::a` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R1+R4`** | `F-003` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::a` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R1+R4`** | `F-002` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::b` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R1+R4`** | `F-004` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::a` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R1+R4`** | `F-005` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::c` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R1+R4`** | `F-006` | `RBI-MSME-AMENDMENT-2026-8bc69adf::3-...::d` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R2`** | `F-001`..`F-009` (`9` findings) | `RBI-UCB-CREDIT-FACILITIES-2026-1acf465a::*` | `skipped / false / false / 0` | `skipped / false / false / 0` | `skipped / false / false / 0` |
| **`R3`** | `—` (`0` findings) | Halted at `A1` schema check | `—` (`not run`) | `—` (`not run`) | `—` (`not run`) |
| **`R5`** | `—` (`0` findings) | Halted at `A1` schema check | `—` (`not run`) | `—` (`not run`) | `—` (`not run`) |

### Did `policy_vs_rule` Run on `R1+R4`, and `P64` Policy Clause Correctness
- **Did `policy_vs_rule` run in this OpenTyphoon `R1+R4` run?** **No.** All 6 extracted obligations were Layer-3 disputed (`disputed_count=6`, `C3_RETRY_CEILING=0`), causing all three C5 comparisons on `F-001..F-006` to emit `skipped` (`ran=false`). By contrast, on the pre-switch `63fe8a3` baseline (`fix_r1_real_policy.json`), `policy_vs_rule` **did** execute for `F-001` and `F-002` (`compared / true / true / 3` and `4` entries respectively), confirming its first live execution on real PDFs happened on `63fe8a3`.
- **`P64` Policy clause correctness & `select_best_policy_hit()` audit:**
  - `select_best_policy_hit()` **is** in the Layer 5 retrieval path (`src/orchestrator/pipeline.py:463`), filtering raw `HybridIndex.search(..., k=5, kind=DocType.POLICY)` results.
  - Raw `HybridIndex` hits before `select_best_policy_hit()` on the R1 ₹20 lakh obligation:
    1. `KVB-MSME-POLICY-f10c4a56::part-a-policy-of-msme-credit::9-concessions-to-msmes::c` (`score=0.0328`)
    2. `...::9-concessions-to-msmes::d` (`score=0.0320`)
    3. `...::2-credit-guarantee-schemes::a` (`score=0.0308`)
    4. `...::9-concessions-to-msmes::f` (`score=0.0306`)
    5. `...::2-credit-guarantee-schemes::v` (`score=0.0296`)
  - **`...9-concessions-to-msmes::c` text (exact policy match for R1 `3::a`):**  
    > `"c) It is mandated not to accept collateral security for exposure up to Rs.20 lakh extended to units in the MSE sector. Collateral-free loan is provided up to Rs.20 lakh to all enterprises financed under the Prime Minister Employment Generation Programme (PMEGP) which is administered by KVIC. Therefore, Loans to MSE up to Rs.20 lakh shall be extended without insisting for / taking any collateral security by covering with Credit Guarantee under CGTMSE Scheme, as applicable."`
  - **Settlement:** `9-concessions-to-msmes::c` **is the exact right policy clause** for R1 `3::a`. The `action_differs` (`prohibit` vs `require`) reported on `63fe8a3` came from the second sentence (`"shall be extended without insisting for / taking any collateral security"`, normalised as `require`) vs `"not to accept collateral security"` (`prohibit`) — both express the collateral-free mandate. Conversely, **`9-concessions-to-msmes::d`** (matched to `F-002` `3::b` on `63fe8a3`) is the Gold/Silver voluntary pledge exception (`"Loans sanctioned by Banks against voluntary pledge of Gold and Silver as collateral..."`) and is **not** the right provision for the new ₹25 lakh discretionary limit in `3::b` (which KVB policy currently lacks).

---

## 3. Clause Identity & Resolution (`§3`: `P60`–`P63`)

### `P60` · ID Stability
Edited one word on R1's extracted heading fragment via Track A's exact `segment(..., styles=...)` code path (`"3. The Amendment Directions modify the Directions as below:"` -> `"3. The Modification Directions modify the Directions as below:"`):
- **Held (`1`):** `RBI-MSME-AMENDMENT-2026-8bc69adf::preamble`
- **Changed (`5`):** `::3-the-amendment-directions-modify-the` and its children `::a`, `::b`, `::c`, `::d` all re-slugged cleanly to `::3-the-modification-directions-modify-the` (`::a..d`).
- **Secondary observation:** When generating a physically modified PDF copy on disk (`r1_mod.pdf`), the document prefix itself also changes (`RBI-MSME-AMENDMENT-2026-8bc69adf` -> `R1-MOD-799ce4bc`) because `document_id` hashes filename stem + PDF SHA-256.

### `P61` · Rule Resolution (`tests/fixtures/standalone/rule_repository.json`)
- **Runtime recorded in `provider_*.json`:** `None` on all findings (`R1+R4` disputed at L3; `R2` `applicability=FALSE`; `R3`/`R5` halted).
- **Direct resolver check over all extracted obligations (`offline` run of `resolve_rule_for_obligation`):**
  - `R1+R4` (`6` findings): `F-001`, `F-002`, `F-003`, `F-004`, `F-006` resolved to `RULE-MSE-COLLATERAL-01` via `obligation_semantic_match` (`tokens=['collateral', 'security']` / `['collateral', 'free']` / `['collateral', 'requirement']`). `F-005` (`CGTMSE`) was `unmatched`. *(Note: `F-006` gold/silver collateral matched `RULE-MSE-COLLATERAL-01` over-broadly on tokens `['collateral', 'free']`.)*
  - `R2` (`9` findings): `8/9` unmatched; **`F-004` (`c-credit-facilities-against-deposits::ii`, FD/TDR sanction prohibition) falsely matched `RULE-MSE-TAT-01` (`Turnaround time for MSE sanction`) via single-token overlap `tokens=['sanction']`**. (The exact same false match occurred on `v2[4]` in `rbi_pdf_v2`.)
  - `R3` & `R5` standalone: `0` obligations extracted before schema halt (`R5` target obligations from `rbi_pdf_v2` were all `unmatched` against the 3 MSE collateral/prepayment/TAT rules in `rule_repository.json`).

### `P62` · Active Obligation Resolution (`tests/fixtures/standalone/active_obligations.json`)
- **Matches across ALL five documents (`R1..R5` + `rbi_pdf_v2`):** **`0`** (`conflicts = []` on every finding). `active_obligations.json` holds one legacy obligation (`OBL-LEGACY-0042`: `"Banks may levy pre-payment charges on business loans above Rs. 50 lakh."`), which has zero overlap with R1, R2, R3, or R5. On these PDFs, **`conflicts_found: 0` strictly reflects non-overlap with `active_obligations.json` rather than exhaustive conflict clearance**.

### `P63` · Cold Determinism (R1, Two Separate Subprocesses)
Ran `scripts.run_pipeline` on `rbi_msme_amendment_2026.pdf` twice cold (`LLM_CACHE_DIR` isolated per subprocess):
- **Track A output (`clause_id`s, `char_start`, `char_end`, fragment bboxes):** **100% identical** (`6` clauses).
- **Track B live Typhoon output at `temperature=0.0`:** **Non-deterministic across cold runs:**
  - `p63_cold_run1.json` (`run-20261208T203532Z`): `blocked=True, findings=0, escalations=5` (`typhoon-1` emitted invalid `obligations.1.action = 'advise'` twice -> halted at A1).
  - `p63_cold_run2.json` (`run-20261208T203610Z`): `blocked=False, findings=6, escalations=1, disputed_count=6` (matched `provider_r1_r4.json` clauses/actions/thresholds verbatim).

---

## 4. End-to-End Provenance Traces (`§5`)

### 5.1 R1 — ₹20 lakh Collateral Prohibition (`provider_r1_r4.json`, `run-20261208T201321Z`)
- **PDF page -> fragment:** Page `1`, 4 `native` fragments (`confidence=1.0`, `groundable=True`, `ocr_engine=None`):
  - `[108.0, 480.48, 541.96, 496.86]`: `"(a) Banks are mandated not to accept collateral security in the case of loans up to"`
  - `[126.0, 501.18, 541.96, 517.56]`: `"₹20 lakh extended to units in the MSE sector. Banks are also advised to extend"`
  - `[126.0, 521.88, 541.96, 538.26]`: `"collateral-free loans up to ₹20 lakh to all units financed under the Prime"`
  - `[126.0, 542.58, 541.96, 558.96]`: `"Minister Employment Generation Programme (PMEGP) administered by KVIC."`
- **Clause:** `RBI-MSME-AMENDMENT-2026-8bc69adf::3-the-amendment-directions-modify-the::a`, `char_start=876`, `char_end=1184`, `requires_review=False`.
- **`full_text` span:** `full_text[876:1184] == clause.text` (`True`, exact substring slice).
- **`ContextPack`:** Reconstructable deterministically via `build_context_pack(reg, [cid])` (`requires_review=False`, `review_reasons=[]`), **but NOT saved verbatim in stored run artifacts or `audit.db`**.
- **A1 obligation -> C1 -> A2 -> C2 -> C3:** `A1` extracted `quote="Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh extended to units in the MSE sector."`, `action="prohibit"`, `threshold={"value": 2000000, "unit": "INR", "comparator": "<="}`; `C1` grounded (`audit` seq `25: grounded`); `A2` extracted `5` obligations; `C3` flagged `disagree` (`a1_count=3, a2_count=5, agreed_count=0, matched_count=2, conflicts=2, only_in_a1=[1], only_in_a2=[1,3,4]`); C2 did not auto-promote (`disputed`). *(Note: `provider_r1_r4.json` does not store raw A1/A2 lists separately for disagreed clauses outside `Escalation.evidence`, though `C3` event is audited.)*
- **C4 -> Debate -> C5 -> ChangeIntent:** `C4` = `TRUE` (`scheduled_commercial_bank_private`, `lends_to_mse=true`); `Layer4` triggered debate (`has_l3_disagreement=true`); `A5` ruled `applies`; **`C5 diff = skipped / skipped / skipped` (`rule_resolution = None`, `change_intents = []`)** because L3 disagreed.
- **Finding (`F-001`):** `risk_score=70`, `decision_1="pending"`, `decision_2="pending"` (in `RunStore` `run-20261208T201321Z.json`, omitted from `scripts/run_pipeline.py` CLI summary JSON), `sla_tier="exception_record"` (`effective_date=2026-04-01` vs `2026-12-08`).
- **Reconstruction gaps from `provider_r1_r4.json` alone:** `clause` `char_start/char_end`, `full_text`, `ContextPack`, and `decision_1`/`decision_2` require re-running deterministic Track A (`process_document`) or reading companion `RunStore` JSON (`run-20261208T201321Z.json`).

### 5.2 R3 — Scanned Variant (`provider_r3_scanned.json`, `run-20261208T202304Z`)
- **PDF page -> fragment:** Page `1`, `doctr` OCR fragments on `::a`:
  - `[46.35, 553.01, 578.71, 571.57]` (`conf=0.99999`, `groundable=True`): `"(a) Banks are mandated not to accept collateral security in the case of loans up to"`
  - `[68.62, 578.53, 577.95, 594.00]` (`conf=0.97153`, **`groundable=False`**, `warnings=("identifier_sanity: amount 'R20 lakh' has corrupted currency prefix (possible '₹'/'Rs.')",)`): `"R20 lakh extended to units in the MSE sector. Banks are also advised to extend"`
  - `[69.39, 604.05, 577.95, 621.84]` (`conf=0.99998`, **`groundable=False`**, `warnings=("identifier_sanity: amount '20 lakh' missing expected currency marker (possible dropped '₹'/'Rs.')",)`): `"collateral-free loans up to 20 lakh to all units financed under the Prime"`
  - *(Plus `preamble` fragment at `conf=0.6112 < 0.85`, `low_confidence=True, groundable=False`.)*
- **Clause:** `RBI-MSME-AMENDMENT-2026-SCANNED-da8c8751::3-the-amendment-directions-modify-the::a`, offsets `(817, 1124)`, **`requires_review=True`**, `review_reasons=("identifier_sanity: amount 'R20 lakh'...", "identifier_sanity: amount '20 lakh'...")`.
- **Execution termination at Layer 3:** `A1` ran once (`typhoon-1`), emitted invalid `obligations.1.action = 'advise'` twice -> `AgentError` -> `pipeline_halted (BLOCKED)` with `1` `technical` escalation and `5` `C3_coverage` escalations (`cov-...::a` cites `"are mandated"`, page `1`, bbox `[46.35, 553.01, 578.71, 571.57]`). `C1`, `C2`, `C3`, `C5`, `ChangeIntent`, and `Finding` hops could not be reached in this run.

---

## 5. Held-Out `rbi_pdf_v2` Evaluation (`§6`: `P65` & `P66`)

### `P65` · Before vs After (`use_cache=False`, Single-Shot Run)

| Metric | Before (`heldout-pdf-v2-20261208T094526Z`) | After (`heldout-pdf-v2-20261208T203900Z`) | Driver of Change |
|---|---|---|---|
| **`verified_only` Precision** | `1.0000` (`1/1`) | `1.0000` (`4/4`) | Unchanged (`0` false positives) |
| **`verified_only` Recall** | `0.0714` (`1/14`) | **`0.2857`** (`4/14`) | Typhoon same-model pass-1 consistency + R2 `A1/A2` agreement on 4/7 clauses (`C3_RETRY_CEILING=0`, not independent confirmation) |
| **`verified_only` F1** | `0.1333` | **`0.4444`** | Driven by `1 -> 4` verified TPs (`rbi-pdf-v2-2, 4, 7, 8`) |
| **`verified_only` `threshold_exact_match`** | `0.0000` (`0/6`) | `0.1667` (`1/6`) | `rbi-pdf-v2-2` (`24 months <=`) agreed by A1 & A2 on pass 1 |
| **`verified_plus_disputed` Precision** | `1.0000` (`8/8`) | `0.8000` (`12/15`) | R5 `A1` extracted 3 extra items in `::5::i--2` (`2` duplicate `require` keys, `1` `'report'` dispute action) |
| **`verified_plus_disputed` Recall** | `0.5714` (`8/14`) | **`0.8571`** (`12/14`) | Typhoon `A1` extracted all `5` obligations from `R5::5::i--2` without timing out/failing (`12/14` covered; only `rbi-pdf-v2-5` & `-13` missed) |
| **`verified_plus_disputed` F1** | `0.7273` | **`0.8276`** | Higher R5 extraction recall (`+4` TPs net) |
| **`verified_plus_disputed` `threshold_exact_match`** | `0.3333` (`2/6`) | `0.3333` (`2/6`) | Unchanged (`24 months`, `20 years`, while `20%/10%/60%` comparator `==` vs gold/threshold mismatch or `None` didn't lift exact-match numerator) |
| **`disputed_count` / `rejected_quotes`** | `7` / `0` | `11` (`3` R2 + `8` R5) / `0` | All `8` R5 obligations stayed disputed because A2 missed thresholds & omitted `::5::i--2` |
| **Per-key telemetry (`http_429_count=0`)** | `—` | `typhoon-1`: `4` calls (`med 30142.59 ms`); `typhoon-2`: `3` calls (`med 14604.49 ms`) | `0` 429s, `0` fallbacks |

### `P66` · Side-by-Side Dispute Diagnosis (`11` Disputed Obligations, **Nothing Fixed**)

All `11` disputed obligations fall into **3 distinct disagreement kinds**:
1. **Kind 1 — Subject vs Condition structural inversion (`2` obligations in `R2`: `rbi_ucb::i::ii` 20-year cap, `rbi_ucb::i::2` Tier 3/4 policy):**
   - `A1[0]`: `subject="tenor of housing loans"`, `condition="for Tier 1 and Tier 2 UCBs"` vs `A2[0]`: `subject="Tier 1 and Tier 2 UCBs"`, `condition=None`.
   - `A1[2]`: `subject="tenor of housing loans, including moratorium periods"`, `condition="for Tier 3 and Tier 4 UCBs"` vs `A2[2]`: `subject="Tier 3 and Tier 4 UCBs"`, `condition=None`.
   - **C3 cause:** `only_in_a1=[0, 2]`, `only_in_a2=[0, 2]` — actor/tier inversion in `subject` broke subject matching (`_subject_similarity`) while neither satisfied actor-subject relaxation on both terms cleanly.
2. **Kind 2 — Optional `exceptions` field phrasing conflict (`1` obligation in `R2`: `rbi_ucb::i::4` moratorium restriction):**
   - `A1[4]`: `action="prohibit"`, `subject="moratorium in housing loans"`, `exceptions=[]` vs `A2[4]`: `action="prohibit"`, `subject="housing loans"`, `exceptions=["loans for under construction houses"]`.
   - **C3 cause:** Matched `(4, 4)` at quote/action level, rejected on `field=exceptions` (`Exceptions differ: [] vs ['loans for under construction houses']`).
3. **Kind 3 — Asymmetric `A2` recall & numeric-threshold omission (`8` obligations in `R5`: `A1=8` vs `A2=3`, `matched=0`):**
   - **In `R5::2-micro-small-and-medium-enterprises::i` (`3` obligations: `20%`, `10%`, `60%`):** `A1` extracted `subject="credit to micro and small enterprises"` + `threshold={"value": 20, "unit": "percent", "comparator": "=="}` (similarly `10%`, `60%`); **`A2` set `subject="banks or financial institutions"` and dropped all three thresholds (`threshold=None`)**.
   - **In `R5::5-institutional-arrangements::i--2` (`5` obligations: `45 days`, `3x Bank Rate`, interest, dispute report, working-capital sub-limits):** `A1` extracted all `5`; **`A2` extracted `0` obligations from the clause**.

---

## 6. Must-Hold Verification Checks (`§7`: `P67`–`P76`)

- **`P67` Contract agreement & `extra="forbid"`:** `tests/test_contracts/test_interface_contract_sync.py` passes (after documenting new `Settings` Typhoon fields in `docs/INTERFACE_CONTRACT.md`); verified directly that injecting an undeclared field fails with `extra_forbidden` on `TextFragment`, `Clause`, `ClauseRegistry`, `DocumentRecord`, and `ContextPack`.
- **`P68` Fragment invariants across `R1..R5` (`173` clauses):** `0` native violations (`confidence == 1.0`, `ocr_engine is None`), `0` OCR violations (all OCR fragments carry non-empty `ocr_engine='doctr'` or `'rapidocr'`).
- **`P69` Confidence-as-proxy audit:** Audited every occurrence of `confidence` / `min_confidence` across `src/`. Every downstream gate reads `has_ocr`, `is_scanned_doc`, `requires_review`, `lexical_doubt`, `low_confidence`, or `groundable` instead of using `confidence < 1.0` as an OCR proxy:
  - `src/checks/c4_applicability.py:188-195` (`can_auto_pass`: checks `ob.has_ocr`, `ob.is_scanned_doc`, `requires_review`, `record.is_scanned_doc`, `clause_on_failed_page`, `clause.needs_human_review`)
  - `src/orchestrator/machine.py:593-623` (reads `has_ocr`, `is_scanned`, `clause_review` — propagates `min_confidence` as metadata)
  - `src/orchestrator/pipeline.py:540-547` (explicitly separates `has_ocr`, `is_scanned_doc`, `requires_review`, and OCR floor check `< 0.85`)
  - `src/report/risk.py:50` (`if ob.has_ocr or (record is not None and record.is_scanned_doc)`)
  - `src/contracts/fragment.py:25-44`, `src/contracts/clause.py:55`, `src/contracts/context.py:28`
- **`P70` `find_quote()` / `find_quote_spans()` round-trip across `R1..R5` (`173` clauses):** Raw slice round-trips passed **`6/6` (R1), `16/16` (R2), `8/8` (R3), `117/117` (R4), `26/26` (R5)** (`0` mismatches).
- **`P71` Non-groundable fragment failure:** Confirmed `ground()` returns `reason='fragment_not_groundable'` for low-confidence OCR fragments, distinct from `reason='quote_not_present_in_source'` on absent quotes.
- **`P72` & `P73` Review & failed-page gates:** Confirmed `requires_review=True` raises `low_confidence` escalations, forces `can_auto_pass() == False`, and attaches `human_review_required=True` + `review_reasons=['has_ocr', 'is_scanned_doc', 'requires_review']` onto `ChangeIntent`; confirmed a clause touching `DocumentRecord.failed_pages=[2]` produces `0` `ChangeIntent`s with `gate_blocks=['Blocked: clause touches failed_pages=[2]']` and escalation `'Clause overlaps DocumentRecord.failed_pages=[2]'`.
- **`P74` Table row grounding (R4 page 25 cluster annexure):** Attempting `ground("1 | Brass | Haryana | Jagadhari", pol_reg)` grounds at `char_offset=99` (Track A retains `|` cell delimiters), whereas space-joined `"1 Brass Haryana Jagadhari"` fails **visibly** (`grounded=False`, `reason='quote_not_present_in_source'`), recorded in C6 SQLite audit (`actor='C1', outcome='rejected'`).
- **`P75` Audit chain verification (fresh process):** `AuditLog.verify_chain() == True` on `R1+R4` (`60` events), `R2` (`62` events), `R3` (`4` events), `R5` (`4` events), and `rbi_pdf_v2` (`31` events). **Gap noted:** One trace ID does **not** run all the way from Track A ingest through Layer 6 — Track A `process_document()` does not write into C6 `AuditLog` (`AuditLog` starts at `Orchestrator.pipeline_started`, `policy` extraction uses `-policy` suffix trace ID, and `A3`/`A4`/`A6` do not write individual actor rows).
- **`P76` Hardcoded value audit:** Found `scripts/run_pipeline.py:195` & `scripts/track_b_e2e.py:267` hardcode `"live_nim"` for all non-offline live runs (so Typhoon runs report `"mode": "live_nim"`), `src/orchestrator/machine.py:560` hardcodes `"A1 and A2 disagreed after 2 retries; confirm the correct obligation."` even when `retry_ceiling=0`, and `scripts/run_pipeline.py:206` populates `model_ids` from static config rather than resolved models (while `"models"` computes runtime resolved lists cleanly).

---

## 7. Full Test Suite (`§8`, Both Tracks)

Command: `.venv\Scripts\python.exe -m pytest tests/ -v --basetemp=storage\.pytest_tmp_pc`  
Result: **`312 passed, 4 failed`** in **`833.00s`** (`0` skipped, `0` xfailed, **`0` Track B failures**).

Exact 4 unmodified Track A baseline failures:
1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` — `assert len(artifacts.registry.find_quote("collateral-free loans up to 20 lakh")) == 1` failed (`0 == 1`) because `identifier_sanity` flagged missing currency prefix on `'20 lakh'`, marking that fragment ungroundable too.
2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` — `assert out == good_res` failed (`blurry` vs `clear clause text`) because `OcrCascade` selection retains primary stub output over fallback in that case.
3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` — `assert quality_gate(results).passed is True` failed (`False`) because 1/244 lines on KVB page 25 scores `0.6854 < 0.85`.
4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` — `Failed: DID NOT RAISE OcrEscalation` because `OcrCascade` returns degraded output rather than raising `OcrEscalation`.

---

## 8. Closing Assessment (`§9`)

1. **Which of the 6 previously-silent misses are now visible, and which remain invisible:**  
   - Previously on `heldout-pdf-v2-20261208T094526Z`, `verified_plus_disputed` missed `6` of `14` gold obligations (mostly inside `R5` when `A2`/extractors failed). On standalone full `R5`, **`3` of those `R5` gold misses (`rbi-pdf-v2-12, 13, 14` in `::5-institutional-arrangements::i--2`) are now visibly flagged by `C3_coverage`** when zero obligations emerge.  
   - **What remains invisible to `C3_coverage`:**  
     (a) All `3` `R5::2::i` misses (`rbi-pdf-v2-9, 10, 11`) when isolated in `::2-micro-small-and-medium-enterprises::i`, because Track A splits the `"are advised to achieve"` lead-in verb into the parent clause leaving sub-clause `::i` with zero lexical modal cues; and  
     (b) Partial-clause misses (`rbi-pdf-v2-5` in `R2::i::4`, `rbi-pdf-v2-13` in `R5::5::i--2` when extracted in `rbi_pdf_v2`), because `C3_coverage` only triggers when a clause yields `0` obligations total — not when 1 out of 2+ obligations inside a clause is dropped.
2. **Whether `policy_vs_rule` ran on real input, and what it found:**  
   - **On this OpenTyphoon run (`integration/provider-chain`): No** (`skipped` on all 6 findings of `R1+R4` because all 6 were Layer-3 disputed). It **did** execute for the first time on `63fe8a3` (`fix_r1_real_policy.json`), where on `F-001`/`F-002` it found `3` and `4` policy-vs-rule drifts (live `RULE-MSE-COLLATERAL-01` at `₹5 lakh` / `2024-03-11` vs KVB policy `₹20 lakh` / `prohibit` vs `require`).
3. **Dispute diagnosis (no fixes applied):**  
   - Across `rbi_pdf_v2`'s `11` disputed obligations (`3` `R2`, `8` `R5`), every conflict reduces to 3 mechanisms: (i) A1 topic-in-subject + condition vs A2 actor-in-subject + `condition=None` (`2`), (ii) A2 copying condition text into `exceptions` (`1`), and (iii) A2 omitting numeric thresholds (`3`) or missing an entire multi-obligation clause (`5`).
4. **What is still not demonstrated:**  
   - End-to-end execution of `policy_vs_rule` on OpenTyphoon (`R1+R4` halted comparison because pass-1 L3 disagreed on all `6`); live Typhoon-to-NIM runtime failover under real provider exhaustion (`0` fallbacks occurred live); the 161-page `rbi_prepayment_charges.pdf` under 4-key Typhoon; and scanned `R3` OCR fragments passing all the way through Layer 5–6 under OpenTyphoon (blocked at Layer 3 by `'advise'`).
5. **Single result we are least confident is correct, and why:**  
   - **`R3` and `R5` halting completely (`0` findings) alongside `R1`'s `p63_cold_run1` vs `p63_cold_run2` non-determinism on `typhoon-v2.5-30b-a3b-instruct` at `temperature=0.0` (plus `RULE-MSE-TAT-01`'s false match on `R2` fixed-deposit prohibition via token `'sanction'`).** Concretely, `typhoon-v2.5-30b-a3b-instruct` alternates non-deterministically at `temperature=0.0` between invalid action `'advise'` (halting `R1` run 1 & `R3` completely) and valid extraction (`R1` run 2 & `R1+R4`), while `R5` failed on `'identify'`/`'implement'`. Whenever an extraction model invents outside-schema verbs, the pipeline correctly halts safely, leaving the bank's rule/policy comparison unexecuted — and even where extraction succeeds, single-token semantic matching (`'sanction'`) can bind an unrelated UCB deposit prohibition to an MSE turnaround-time SLA rule.
6. **Is this system fit to put a regulatory change in front of a compliance officer, and what would you tell them it cannot do?**  
   - **Verdict: Conditional "supervised co-pilot only" — NOT ready for autonomous or single-pass compliance sign-off, usable only as a bounded human-in-the-loop triage aid with explicit safety gates.**  
   - **What it CAN safely guarantee:** It will never invent an ungrounded quote (`C1` exact raw matching + `fragment_not_groundable` blocked fabricated/garbled OCR lines), never silently auto-pass an OCR/scanned/review-flagged clause (`can_auto_pass=False` enforced in code, `human_review_required=True` propagated cleanly to `ChangeIntent`), never silently fabricate a failed page, never conceal same-model family collapse (`a1_a2_same_family: true` & caveat surfaced explicitly), and preserves tamper-evident `C6` SQLite hash-chained audit logs from Orchestrator through Layer 6.  
   - **What I would tell a compliance officer it CANNOT do today:**  
     1. **It does not have independent double-reading verification on OpenTyphoon:** `a1`, `a2`, `a3`, and `a4` all run on one 30B model (`typhoon-v2.5-30b-a3b-instruct`), so any `a1/a2` agreement proves prompt consistency only, not independent model confirmation.  
     2. **It can fail closed (halt entire circulars/Master Directions) or miss obligations on dense legal prose:** `typhoon-v2.5-30b-a3b-instruct` is non-deterministic at `temperature=0.0` across identical cold PDFs and fails schema validation on complex RBI verbs (`'advise'`, `'identify'`, `'implement'`), and `C3_coverage` cannot detect omitted obligations inside clauses whose modal lead-in sits in a parent clause (`R5::2::i`) or when *some* but not all obligations in a paragraph were extracted (`rbi-pdf-v2-5`, `rbi-pdf-v2-13`).  
     3. **It cannot authoritatively clear conflicts or map rules automatically without repository curation:** `conflicts_found: 0` today only checks one stale legacy prepayment fixture rule (`OBL-LEGACY-0042`), and keyword rule fallback (`RULE-MSE-TAT-01` via `'sanction'`) plus heuristic policy matching (`9-concessions-to-msmes::d` vs `3::b`) still produce false links that a human must verify against the quoted PDF page before acting.
