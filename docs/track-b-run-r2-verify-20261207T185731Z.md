# Track B — Round 2 Verification Run (`r2-verify-20261207T185731Z`)

**Human-Readable Report:** `docs/track-b-run-r2-verify-20261207T185731Z.md`  
**Structured Data Artifact:** `storage/track_b_run_r2-verify-20261207T185731Z.json`  
**Persisted Audit Log:** `storage/audit/r2-verify-20261207T185731Z.db` (`242` events, hash-chain verified)  
**Persisted RunStore:** `storage/runs/r2-verify-20261207T185731Z/`  

---

## Comparison Against Previous Run (`standalone-fixed-20261207T160527Z` vs `r2-verify-20261207T185731Z`)

| Document / Metric | Previous (`standalone-fixed-20261207T160527Z`) | Current (`r2-verify-20261207T185731Z`) | Cause of Movement |
| --- | --- | --- | --- |
| **D1 Obligations** | `2` | `2` verified (`+4` disputed-debated = `6` total) | Verified count unchanged; B3 surfaced 4 L3-disputed obligations into Findings/debates |
| **D1 `circular_vs_policy` / `circular_vs_rule` / `policy_vs_rule`** | `0` / `3` / `3` | `8` / `8` / `6` | A1 now extracts `policy_forms` (`5/5` clauses); `policy_vs_rule` is distinct from `circular_vs_rule` |
| **D1 `ChangeIntent` / `Findings` / `Conflicts` / `Debate`** | `4` / `2` / `0` / `False` | `6` / `6` / `4` / `True (4 debates)` | A6 generates 3 intent types (`policy_redraft`, `rule_change`, `policy_vs_rule_drift`); B3 routes 4 L3 disagreements |
| **D1 Wall Clock** | Not tracked per-doc (`17.25s` total) | `104.85s` | Live `A5` calls (`nemotron-3-ultra-550b-a55b`) for 4 debates + `A6` calls |
| **D2 Obligations** | `1` | `1` verified (`+1` disputed-debated = `2` total) | B3 surfaced 1 disputed obligation (`para-203`) alongside verified `para-116` |
| **D2 `circular_vs_policy` / `circular_vs_rule` / `policy_vs_rule`** | `0` / `0` / `0` (`[]`) | `null` / `null` / `null` (`skipped`) | Uncompared `FALSE` findings now emit explicit `skipped` (`null`) instead of `[]` |
| **D2 `ChangeIntent` / `Findings` / `Conflicts` / `Debate`** | `0` / `1` / `0` / `False` | `0` / `2` / `1` / `True (1 debate)` | B3 routed 1 disputed obligation (`para-203`) through debate into Findings |
| **D2 Wall Clock** | Not tracked per-doc | `29.13s` | Live `A5` debate call on `disputed-1` |
| **D3 Obligations** | `3` | `2` verified (`+4` disputed-debated = `6` total) | D3 now matches D1 (`2` verified + `4` disputed) cleanly |
| **D3 `circular_vs_policy` / `circular_vs_rule` / `policy_vs_rule`** | `0` / `4` / `4` | `8` / `8` / `6` | Real policy forms extracted; `policy_vs_rule` distinct from `circular_vs_rule` |
| **D3 `ChangeIntent` / `Findings` / `Conflicts` / `Debate`** | `6` / `3` / `0` / `False` | `6` / `6` / `4` / `True (4 debates)` | B3 routed 4 L3 disagreements to debate/Findings (`skipped` diffs, `0` new intents) |
| **D3 Wall Clock** | Not tracked per-doc | `118.90s` | Live `A5` calls for 4 debates |
| **D4 Obligations** | `2` | `2` verified (`+4` disputed-debated = `6` total) | Same underlying D1 document under incomplete profile (`bank_category` missing) |
| **D4 `circular_vs_policy` / `circular_vs_rule` / `policy_vs_rule`** | `0` / `0` / `0` (`[]`) | `null` / `null` / `null` (`skipped`) | `UNKNOWN` skips Layer 5 rather than emitting `[]` |
| **D4 `ChangeIntent` / `Findings` / `Conflicts` / `Debate`** | `0` / `0` / `0` / `False` | `0` / `4` / `4` / `True (6 debates)` | B2 ran debate on both `UNKNOWN` verified obligations + B3 ran on 4 `UNKNOWN` disputed obligations |
| **D4 Wall Clock** | Not tracked per-doc | `182.92s` | Live `A5` calls for 6 debates |
| **Agreement Rate (D1–D4)** | `0.0` (0/3 D1 retry attempts; hardcoded `before: 1.0`) | `0.3182` (`7/22` final obligations across D1–D4; `retry_attempt_agreement_rate: 0.0`) | Denominator fixed per A3 from D1 retry attempts to final-pass obligations across all 4 documents |
| **Total Wall Clock** | `17.25s` (mostly cached, no policy/debates/held-out) | `700.63s` | Includes policy extraction, 15 `D1–D4` debates (`nemotron-3-ultra`), and live P20–P35 + P32 held-out eval |

---

## 1. Run Metadata & Field Provenance

- **Run ID:** `r2-verify-20261207T185731Z`
- **Timestamp (UTC):** `2026-12-07T18:57:31.729723+00:00`
- **Branch:** `track-b/fix-round-2`
- **Commit:** `4afd08844f63ccee6d6f9f26001182739442ec68`
- **Run Mode:** `MIXED` (`137` LLM calls: `82` cache hits, `55` external live NIM calls)
- **Fixture Set:** `tests/fixtures/standalone`
- **Ingest Order:**
  1. `policy:KVB-MSME-POLICY-2026` (`registry_kvb_policy.json`, `5` clauses normalised)
  2. `D1:registry_rbi_amendment.json` (with `bank_profile.json`, `is_scanned=False`)
  3. `D2:registry_rbi_ucb.json` (with `bank_profile.json`, `is_scanned=False`)
  4. `D3:registry_rbi_amendment_ocr.json` (with `bank_profile.json`, `is_scanned=True`)
  5. `D4:registry_rbi_amendment.json` (with `bank_profile_incomplete.json`, `is_scanned=False`)
- **Configured Model Slots (`config/models.toml`):**
  - `a1`: `minimaxai/minimax-m3.1-flash` (`family=minimaxai`, `fallback=poolside/laguna-xs-2.1`, `extra_fallbacks=[nvidia/nemotron-3.5-super-vl-120b-a12b, nvidia/nemotron-3-ultra-550b-a55b]`)
  - `a2`: `nvidia/nemotron-3.5-super-vl-120b-a12b` (`family=nvidia`, `fallback=nvidia/nemotron-3-ultra-550b-a55b`, `extra_fallbacks=[poolside/laguna-xs-2.1]`)
  - `a3`: `minimaxai/minimax-m3.1-flash` (`family=minimaxai`, `fallback=poolside/laguna-xs-2.1`, `extra_fallbacks=[nvidia/nemotron-3.5-super-vl-120b-a12b]`)
  - `a4`: `poolside/laguna-xs-2.1` (`family=poolside`, `fallback=nvidia/nemotron-3.5-super-vl-120b-a12b`, `extra_fallbacks=[minimaxai/minimax-m3.1-flash]`)
  - `a5`: `nvidia/nemotron-3-ultra-550b-a55b` (`family=nvidia`, `fallback=nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, `extra_fallbacks=[]`)
  - `mid`: `minimaxai/minimax-m3.1-flash` (`family=minimaxai`, `fallback=nvidia/nemotron-3.5-super-vl-120b-a12b`, `extra_fallbacks=[poolside/laguna-xs-2.1]`)
  - `embed`: `local` `BAAI/bge-m3` (`family=baai`)

### Computed vs `null` Field List (see also P36)
- **Computed from this run:** `metadata.{run_id, timestamp_utc, branch, commit, configured_models, audit_db_path, runs_dir, run_mode}`, `seam_checks.*`, `policy_extraction.*`, `documents[*].{wall_clock_seconds, verified_obligations_count, disputed_debated_count, obligations, comparisons_summary, findings_count, findings, change_intent_count, applicability_and_auto_pass, seam_review_flags, conflicts, debates_summary, c2_summary, pipeline_notes}`, `corpus_summary.*`, `probes.P2_P5_isolation..P36_hardcoded_value_audit`, `operations.{wall_clock_seconds_total, llm_calls, cache_hits, external_calls, llm_call_log}`, `test_suite.*`, `comparison_against_previous_run.*`.
- **Static input descriptors (non-measurement):** `metadata.fixture_set`, `metadata.ingest_order`.
- **`null` fields & explicit reasons:**
  1. `operations.http_429_count`: HTTP status retry count is internal to `tenacity`/OpenAI client and not exposed on `Usage`.
  2. `documents[D2,D4].comparisons_summary.*.{entries, entry_count}`: Skipped due to `FALSE`/`UNKNOWN` applicability.
  3. `documents[*].findings[disputed-*].diff` entries: Disputed L3 disagreements bypass Layer 5 `diff_forms` (`skipped`).
  4. `documents[*].obligations[*].fallback_model_used` (all except D2): Primary model answered without fallback.
  5. `probes.P35_model_fallback.fallback_calls[*].fallback_reason` (D2 cached hits): `storage/llm_cache` `Usage` records `model` without storing `fallback_reason`.
  6. `documents[*].findings[*].left_provenance.policy_vs_rule.clause_id` on D2, D4, and disputed findings: `HybridIndex` policy lookup only executes in Layer 5 on `TRUE` verified obligations.
  7. `documents[*].debates_summary.per_obligation[*].{models, ruling, confidence}` on `D1/D2/D3` verified obligations: No debate trigger fired.

---

## 2. Per-Document Details (`D1`–`D4`)

### 2.1 Obligations & Provenance Models

- **D1 (`registry_rbi_amendment.json`, `bank_profile.json`, NATIVE, `104.85s`):**
  1. `ob-1` (`verified`): clause `RBI-2025-26-206::para-4-1::b`, `require`, subject `"Collateral free loans to all units financed under the Prime Minister Employment Generation Programme administered by KVIC"`, condition `"all units financed under the Prime Minister Employment Generation Programme administered by KVIC"`, threshold `<= 2,000,000 INR`, exceptions `[]`, effective `2026-04-01`, quote[:80] `"Banks shall extend collateral free loans up to Rs. 20 lakh to all units financed"`, grounded `True`, provenance `{has_ocr: false, is_scanned_doc: false, verified_by: maker_checker, requires_review: false}`, confidence `1.0`, applicability `TRUE`, `can_auto_pass=True`, **`model_used="minimaxai/minimax-m3.1-flash"`**, fallback `null`.
  2. `ob-2` (`verified`): clause `RBI-2025-26-206::para-4-1::c`, `permit`, subject `"Dispensing with collateral for loans to MSE units"`, condition `"on the basis of good track record and financial position of the MSE unit, as per their internal policy"`, threshold `<= 2,500,000 INR`, exceptions `[]`, effective `2026-04-01`, quote[:80] `"Banks may, on the basis of good track record and financial position of the MSE u"`, grounded `True`, confidence `1.0`, applicability `TRUE`, `can_auto_pass=True`, **`model_used="minimaxai/minimax-m3.1-flash"`**, fallback `null`.
  3. `disputed-1` (`disputed_debated`): `RBI-2025-26-206::para-4-1::a`, `prohibit`, `<= 2,000,000 INR`, `verified_by=human, requires_review=True`, `can_auto_pass=False` (`ob.requires_review=True`), `model_used="minimaxai/minimax-m3.1-flash"`.
  4. `disputed-4` (`disputed_debated`, A2-only promoted via C3): `RBI-2025-26-206::effective-date`, `require`, `>= 2026-04-01 date`, `verified_by=human, requires_review=True`, `can_auto_pass=False`, **`model_used="nvidia/nemotron-3.5-super-vl-120b-a12b"`**.
  5. `disputed-2` (`disputed_debated`): `RBI-2025-26-206::para-4-1::d`, `permit`, threshold `null`, `can_auto_pass=False`, `model_used="minimaxai/minimax-m3.1-flash"`.
  6. `disputed-3` (`disputed_debated`, A2-only): `RBI-2025-26-206::para-deletion`, `require`, threshold `null`, `can_auto_pass=False`, **`model_used="nvidia/nemotron-3.5-super-vl-120b-a12b"`**.

- **D2 (`registry_rbi_ucb.json`, `bank_profile.json`, NATIVE, `29.13s`):**
  1. `ob-1` (`verified`): `RBI-2026-27-40::para-116`, `permit`, subject `"Moratorium"`, condition `"housing loans extended for under construction houses"`, threshold `null`, effective `2026-10-01`, quote[:80] `"Moratorium may be allowed only in cases of housing loans extended for under cons"`, grounded `True`, confidence `1.0`, applicability `FALSE`, `can_auto_pass=False` (`applicability=FALSE`), **`model_used="poolside/laguna-xs-2.1"`**, **`fallback_model_used="poolside/laguna-xs-2.1"`**.
  2. `disputed-1` (`disputed_debated`): `RBI-2026-27-40::para-203`, `require`, subject `"Limits on unsecured advances to a single borrower"`, threshold `null` (C3 split thresholds across tiers in retries), applicability `FALSE`, `can_auto_pass=False` (`ob.requires_review=True; applicability=FALSE`), **`model_used="poolside/laguna-xs-2.1"`**, **`fallback_model_used="poolside/laguna-xs-2.1"`**.

- **D3 (`registry_rbi_amendment_ocr.json`, `bank_profile.json`, OCR/scanned, `118.90s`):**
  - Identical 2 verified (`ob-1`, `ob-2`) + 4 disputed (`disputed-1..4`) obligations under `RBI-2025-26-206-SCANNED::*` with `{has_ocr: true, is_scanned_doc: true}`, confidence `0.91`, `can_auto_pass=False` on **every** obligation (`has_ocr=True; is_scanned_doc=True; record.is_scanned_doc=True`), `model_used="minimaxai/minimax-m3.1-flash"` (A1) / `"nvidia/nemotron-3.5-super-vl-120b-a12b"` (A2-only disputed).

- **D4 (`registry_rbi_amendment.json`, `bank_profile_incomplete.json`, NATIVE, `182.92s`):**
  - Identical 2 verified + 4 disputed obligations as D1, all with `applicability_value="UNKNOWN"` (`missing_fields=["bank_category"]`) and `can_auto_pass=False` (`applicability=UNKNOWN`).

### 2.2 The Three Comparisons (`circular_vs_policy`, `circular_vs_rule`, `policy_vs_rule`)

- **D1 & D3 (`ob-1` & `ob-2` ran Layer 5 `diff_forms`; `disputed-1..4` skipped Layer 5):**
  - **Left Provenance:**
    - `circular_vs_policy` & `circular_vs_rule`: left came from `tests/fixtures/standalone/registry_rbi_amendment.json` (`D1`) / `registry_rbi_amendment_ocr.json` (`D3`), clauses `para-4-1::b` (`F-001`) and `para-4-1::c` (`F-002`), normalised by `src.checks.c5_diff.obligation_to_normalised`.
    - `policy_vs_rule`: left came from `tests/fixtures/standalone/registry_kvb_policy.json`, clauses `KVB-MSME-POLICY-2026::para-9::h` (`F-001`) and `KVB-MSME-POLICY-2026::para-9::a` (`F-002`), normalised by `src.knowledge.loader.extract_policy_forms -> obligation_to_normalised`.
  - **D1 / D3 `circular_vs_policy` (`ran=True, found_any=True, count=8` across `F-001` & `F-002`):**
    - `F-001`: `action` (`require` → `prohibit`, `action_differs`), `threshold` (`2000000 INR <=` → `null`, `threshold_moved`), `condition` (`PMEGP/KVIC` → `For all loans granted for business purpose to MSEs...`, `condition_absent`), `effective_date` (`2026-04-01` → `null`, `date_differs`).
    - `F-002`: `action` (`permit` → `prohibit`, `action_differs`), `threshold` (`2500000 INR <=` → `1000000 INR <=`, `threshold_moved`), `condition` (`good track record...` → `Credit facilities sanctioned to units in the Micro and Small Enterprises sector`, `condition_absent`), `effective_date` (`2026-04-01` → `null`, `date_differs`).
  - **D1 / D3 `circular_vs_rule` (`ran=True, found_any=True, count=8`):**
    - `F-001`: `action` (`require` → `prohibit`), `threshold` (`2000000 INR <=` → `null`), `condition` (`PMEGP/KVIC` → `borrower_class == 'MSE' AND purpose == 'business'`), `effective_date` (`2026-04-01` → `2026-01-05`).
    - `F-002`: `action` (`permit` → `require`), `threshold` (`2500000 INR <=` → `500000 INR <=`), `condition` (`good track record...` → `borrower_class == 'MSE' AND facility_amount > 500000`), `effective_date` (`2026-04-01` → `2024-03-11`).
  - **D1 / D3 `policy_vs_rule` (`ran=True, found_any=True, count=6`):**
    - `F-001`: `condition` (`For all loans granted for business purpose...` → `borrower_class == 'MSE' AND purpose == 'business'`), `effective_date` (`null` → `2026-01-05`).
    - `F-002`: `action` (`prohibit` → `require`), `threshold` (`1000000 INR <=` → `500000 INR <=`), `condition` (`Credit facilities...` → `borrower_class == 'MSE' AND facility_amount > 500000`), `effective_date` (`null` → `2024-03-11`).
- **D2 (`FALSE` applicability):** `ran=False`, `found_any=False`, `status="skipped"`, `entries=null` on all 3 pairs for both `F-001` (`ob-1`) and `F-002` (`disputed-1`).
- **D4 (`UNKNOWN` applicability):** `ran=False`, `found_any=False`, `status="skipped"`, `entries=null` on all 3 pairs for `F-001..F-004` (`disputed-1..4`); verified `ob-1`/`ob-2` escalated at Layer 4 with `0` Layer 5 diffs.

### 2.3 Every Finding's Diff & `ChangeIntent` Verification
- **D1 & D3:** Both produced **6 findings** (`F-001` [`ob-1`, `risk=100`], `F-002` [`ob-2`, `risk=95/100`], `F-003..F-006` [`disputed-1..4`, `risk=50..75`, `skipped` diffs, `0` intents]).
  - Both `F-001` and `F-002` produced **3 `ChangeIntent` objects each** (`6` per document, `12` total): `policy_redraft`, `rule_change`, and `policy_vs_rule_drift`.
  - Programmatic `diff_trace_check`: For **all 12 `ChangeIntent` records**, the structured `field=value` target prefix (`action=require`, `action=permit`, `condition=For all loans...`, `action=prohibit`) matched verbatim against that finding's paired `DiffReport`; the only text in `required_state` not in `diff` is `A6GapAnalyst`'s parenthetical explanatory prose summary appended after `field=value` (e.g., `"(The redraft replaces a requirement with a prohibition...)"`), full strings saved per intent in the JSON artifact.
- **D2 & D4:** `2` findings (`D2`) and `4` findings (`D4`), all with `skipped` diffs and `0` `ChangeIntent` objects.

### 2.4 Applicability & Auto-Pass
- **Corpus Summary:** `any_false_or_unknown_can_auto_pass = false` (`false_or_unknown_auto_pass_obligations = []`).
  - `D1`: `ob-1`, `ob-2` → `TRUE` (`bank_category`, `participates_pmegp`/`lends_to_mse`) → `can_auto_pass=True`; `disputed-1..4` → `TRUE` → `False` (`ob.requires_review=True`).
  - `D2`: `ob-1`, `disputed-1` → `FALSE` (`is_cooperative_bank: False`) → `False` (`applicability=FALSE`).
  - `D3`: `ob-1..2`, `disputed-1..4` → `TRUE` → `False` (`has_ocr=True; is_scanned_doc=True; record.is_scanned_doc=True`).
  - `D4`: `ob-1..2`, `disputed-1..4` → `UNKNOWN` (`missing_fields=["bank_category"]`) → `False` (`applicability=UNKNOWN`).

### 2.5 Review Flags from the Seam
- **Per-fragment / per-clause audit:** `KVB-MSME-POLICY-2026` (`5` clauses), `D1`/`D4` (`7` clauses), `D2` (`5` clauses) all carried NATIVE fragments (`confidence=1.0, groundable=True, low_confidence=False, lexical_doubt=False, requires_review=False`). `D3` (`7` clauses) carried OCR fragments (`source="ocr", confidence=0.91, groundable=True, low_confidence=False, lexical_doubt=False`) and `is_scanned_doc=True` — Track B set `has_ocr=True`, `verified_by="human"`, `can_auto_pass=False`, and emitted 2 `low_confidence` escalations.
- **Measurements:**
  1. Undeclared fields in consumed fixture fragments: **`0` found** (`undeclared_fragment_fields_in_fixtures = []`; tested separately in `P22`).
  2. Any quote grounded against a confidence-warning fragment (`low_confidence`, `lexical_doubt`, or `confidence < 0.85`): **`False`** (`D3` fragments had `confidence=0.91` and `low_confidence=False`).
  3. Any review-marked clause reaching a `ChangeIntent` without human review attached: **`False`** (`review_clause_reached_intent_without_human_requirement = False`; `disputed-*` clauses skipped Layer 5, and see `P23` for synthetic OCR/review flow).

### 2.6 Conflicts
- Every obligation across D1–D4 was checked against `active_obligations.json` (`OBL-LEGACY-0042`, subject `"MSE business loans"`, action `"permit"`): **`0` C5 active-obligation conflicts paired** on all 4 documents (`total_finding_conflicts` reflects C3 disagreement notices on `disputed-*` findings: `D1=4, D2=1, D3=4, D4=4`).
- Near-miss scores against `OBL-LEGACY-0042` (`ob-1..disputed-3` on D1/D3/D4, identical subjects):
  - `ob-1` (`require`): `subject_sim=0.1295`, `subj_tok_jacc=0.0526`, `topic_jacc=0.0`, actions `['permit', 'require']`
  - `ob-2` (`permit`): `subject_sim=0.3582`, `subj_tok_jacc=0.2222`, `topic_jacc=0.0`, actions `['permit', 'permit']`
  - `disputed-1` (`prohibit`): `subject_sim=0.2410`, `subj_tok_jacc=0.1667`, `topic_jacc=0.0`, actions `['permit', 'prohibit']`
  - `disputed-4` (`require`): `subject_sim=0.2727`, `subj_tok_jacc=0.3333`, `topic_jacc=0.0667`, actions `['permit', 'require']`
  - `disputed-2` (`permit`): `subject_sim=0.1765`, `subj_tok_jacc=0.0`, `topic_jacc=0.0`, actions `['permit', 'permit']`
  - `disputed-3` (`require`): `subject_sim=0.2857`, `subj_tok_jacc=0.0`, `topic_jacc=0.0`, actions `['permit', 'require']`
  - `D2 ob-1` (`Moratorium`, `permit`): `0.2143 / 0.0 / 0.0`; `D2 disputed-1` (`Limits on unsecured advances...`, `require`): `0.2687 / 0.0 / 0.0`.

### 2.7 Debate
- All 4 triggers (`UNKNOWN`, `has_l3_disagreement`, `is_high_impact`, `len(exceptions)>=2`) were evaluated dynamically via `Layer4/debate_trigger_eval`:
  - **D1 (`4` debates ran on `disputed-1..4`):** `sequence=["A3","A4","A5"]`, models `A3=minimaxai/minimax-m3.1-flash`, `A4=poolside/laguna-xs-2.1`, `A5=nvidia/nemotron-3-ultra-550b-a55b`. Rulings: `disputed-1` `cannot_determine (0.65)`, `disputed-4` `applies (0.92)`, `disputed-2` `cannot_determine (0.65)`, `disputed-3` `cannot_determine (0.60)`. Full `advocate_argument_full` and `challenger_argument_full` stored in `documents[0].debates_summary` in the JSON artifact (and quoted in `P31`). `ob-1` & `ob-2` did not fire (`len(exceptions)=0 < 2`, no L3 disagreement, `UNKNOWN=False`, `is_high_impact=False`).
  - **D2 (`1` debate ran on `disputed-1`):** ruling `does_not_apply (0.95)`; `ob-1` did not fire (`len(exceptions)=0 < 2`).
  - **D3 (`4` debates ran on `disputed-1..4`):** rulings `applies (0.95)`, `applies (0.90)`, `cannot_determine (0.75)`, `applies (0.92)`; `ob-1..2` did not fire.
  - **D4 (`6` debates ran — all `2` `UNKNOWN` verified + `4` `UNKNOWN` disputed obligations):** rulings `ob-1` `cannot_determine (0.70)`, `ob-2` `applies (0.95)`, `disputed-1` `applies (0.95)`, `disputed-4` `applies (0.80)`, `disputed-2` `applies (0.85)`, `disputed-3` `cannot_determine (0.95)`.

### 2.8 Pipeline Notes
- **D1:** `Partial verification: 2 agreed, 1 escalated`, `blocked=False`, `c1_events=29, c2_events=2, c3_events=3, c5_diff_events=2`, `escalation:disagreement:C3:Maker-checker disagreement exceeded retry ceiling`.
- **D2:** `Partial verification: 1 agreed, 1 escalated`, `blocked=False`, `c1_events=20, c2_events=1, c3_events=3, c5_diff_events=0`, `escalation:disagreement:C3:Maker-checker disagreement exceeded retry ceiling`.
- **D3:** `Partial verification: 2 agreed, 1 escalated`, `blocked=False`, `c1_events=29, c2_events=2, c3_events=3, c5_diff_events=2`, `escalation:disagreement:C3:...`, plus 2 `escalation:low_confidence:confidence_floor:OCR or scanned document source requires human verification`.
- **D4:** `Partial verification: 2 agreed, 1 escalated`, `blocked=False`, `c1_events=29, c2_events=2, c3_events=3, c5_diff_events=0`, `escalation:disagreement:C3:...`, plus 2 `escalation:unknown_data:C4:Missing profile field(s): bank_category`.
- **Unlogged observations:** On D1 and D3, `ob-1` (`para-4-1::b`, PMEGP) matched `KVB-MSME-POLICY-2026::para-9::h` (prepayment penalty) in `HybridIndex`, whereas `para-4-1::a` (Rs. 20 lakh collateral limit) landed in `disputed-1` due to an exception difference in C3.

---

## 3. Probes (`P2`–`P36`)

- **P2–P5 (Isolation):** `pack_byte_identical=True`, `pack_covers_full_set=True`, `banned_tokens_found=[]`, `scope_violation_raised=True` (`ScopeViolation`).
- **P6–P7 (C1 variants):** `exact=True, whitespace=True, lowercase=False, dash=False, reworded=False`.
- **P8–P9 (C3 checks):** `identical_agree=True`, `lakh_vs_grouped_agree=True`, `Rs. 7.5 lakh = 750000.0`, `twenty_vs_twentyfive_conflict=True`, `extra_obligation_detected=True`, `retry_ceiling=2`.
- **P10 (C4 injection):** `UnsafePredicateError: Disallowed AST node: Call`, `executed=False`.
- **P12 (HybridIndex):** `docs_indexed=2, chunks_indexed=6`, top-3 collateral matches `para-9::a (0.0325)`, `para-9::b (0.0323)`, `para-10::a (0.0161)`.
- **P14 (Active conflict probe):** `KVB-POLICY-PREPAY-H` vs `OBL-LEGACY-0042` → `['Action conflict with in-force obligation OBL-LEGACY-0042: prohibit vs permit']`.
- **P16–P17 (Governance & tamper probe DB):** `correction_v2=True`, `gold_written=True`, `events=3`, `chain_before=True`, `chain_after=False`, `update_delete_blocked=True`.
- **P19 (Offline replay of D1):** `completed=True`, `external_calls_attempted=0`, `matches_online=True`.
- **P20 (Policy comparison):** `KVB-MSME-POLICY-2026::para-9::b` (*"A composite loan limit of Rs. 1 crore may be sanctioned to enable MSE entrepreneurs to avail term loan and working capital through a single window."*) → `NormalisedForm(subject="Composite loan limit for MSE entrepreneurs", action="permit", threshold=10000000 INR ==)`; D1 comparisons `circular_vs_policy` (`8`), `circular_vs_rule` (`8`), `policy_vs_rule` (`6`).
- **P21 (Missing policy):** With `policy_forms={}`, `F-001` emitted `circular_vs_policy_ran=False` (`status="not_compared_missing_policy"`, `null`), `policy_vs_rule_ran=False` (`status="not_compared_missing_policy"`, `null`), `circular_vs_rule_ran=True` (`4` entries) — **clearly distinguishable from agreement**.
- **P22 (Unknown field at seam):** `TextFragment` rejected `undeclared_track_a_key` with `Extra inputs are not permitted [type=extra_forbidden]`; `ClauseRegistry` rejected `unexpected_registry_field` with `Extra inputs are not permitted [type=extra_forbidden]`.
- **P23 (Review-marked fragment):** `ground()` on `groundable=False` returned `grounded=False, reason="fragment_not_groundable"`. Pipeline run on review-marked OCR clause (`requires_review=True, low_confidence=True, lexical_doubt=True, confidence=0.72`) produced `obligation_requires_review=True, verified_by="human", change_intent_count=1, can_auto_pass=False, human_escalation_emitted=True`. (Note: `ChangeIntent` itself carries no `requires_review` field; review state sits on `Obligation`, `Finding`, `Escalation`, and `can_auto_pass`.)
- **P24 (`find_quote` offsets):** `24/24` real clauses matched verbatim raw slices (`0` mismatches); synthetic `"Section A.\n\n   Banks shall report weekly returns."` returned raw `offset=15`, exact slice match `True`.
- **P25 (`TextFragment` invariants):** `(NATIVE, conf=0.8, ocr_engine="paddle")` failed (`NATIVE TextFragment requires confidence == 1.0, got 0.8`); `(OCR, conf=1.0, ocr_engine=None)` failed (`OCR TextFragment requires confidence < 1.0, got 1.0`).
- **P26 (D1 vs D3):** Both produced `2` verified + `4` disputed (`6` total) with identical `(action, subject, threshold)` tuples, differing only in clause prefix (`RBI-2025-26-206::` vs `RBI-2025-26-206-SCANNED::`).
- **P27 (A2 document identity):** Same clause under `RBI/FAKE-DOC-A` / `PACK-ALPHA` vs `RBI/FAKE-DOC-B` / `PACK-BETA` yielded `outputs_identical=True` and identical SHA256 cache key `39fab535b33d985c348e01f32b3a796e46b3c34cf8ebc6641419eee9856d8507`.
- **P28 (`FALSE` & `UNKNOWN` auto-pass):** `D2::ob-1` (`FALSE`) → `can_auto_pass=False` (`applicability=FALSE`); `D4::ob-1` (`UNKNOWN`) → `can_auto_pass=False` (`applicability=UNKNOWN`).
- **P29 (Conflict matcher on paraphrased real subject):** `"Micro and Small Enterprise units floating-rate credit"` (`prohibit`) vs `OBL-LEGACY-0042` (`"MSE business loans"`, `permit`) returned **`conflicts_detected=[]`** (`subject_similarity=0.338 < 0.45`, `subject_token_jaccard=0.0 < 0.35`, `topic_token_jaccard=0.2308 < 0.25`) — **miss recorded without fixing**.
- **P30 (Debate reachability):** All 3 triggers (`UNKNOWN`, `is_high_impact`, `len(exceptions)>=2`) fired `should_trigger_debate=True` and invoked `A3` (`minimax-m3.1-flash`) → `A4` (`laguna-xs-2.1`) → `A5` (`nemotron-3-ultra-550b-a55b`), returning rulings `applies (0.92)`, `cannot_determine (0.30)`, `cannot_determine (0.95)`.
- **P31 (A3 & A4 independence):** `A3` = `minimaxai/minimax-m3.1-flash` (`minimaxai`), `A4` = `poolside/laguna-xs-2.1` (`poolside`), `families_distinct=True`. Verbatim arguments for `D1::disputed-1`:
  - **A3:** *"The obligation applies because the bank is a scheduled commercial bank and its profile confirms that it lends to MSE-sector units. The clause states: “Banks shall not accept collateral security for loans up to Rs. 20 lakh extended to units in the MSE sector.” From 1 April 2026, the bank must therefore refrain from accepting collateral security for covered MSE loans up to Rs. 20 lakh, except where gold or silver is voluntarily pledged by the borrower within the collateral-free limit."*
  - **A4:** *"The obligation contains a narrow exception for gold and silver pledged voluntarily by the borrower within the collateral-free limit, which may provide a carve-out for certain MSE lending activities. Additionally, the clause applies specifically to loans up to Rs. 20 lakh, meaning larger loans would not fall under this prohibition. The effective date of 1 April 2026 also means any loans extended before this date would not be subject to the restriction."*
- **P32 (Live held-out evaluation):** `run_id = heldout-a1-20261207T190919Z`, frozen prompt `sha256 = 3558b245dea867cdd51afad337f6a4c00a3a1d5a178510f5085404ef490656b9`, `model = minimaxai/minimax-m3.1-flash`, `precision = 0.7692`, `recall = 0.8333`, `f1 = 0.8`, `threshold_exact_match = 0.0` (`strict 0/1`). Failing cases:
  1. `RBI-2023-24-53::para-3-vi`: Gold has 1 `disclose` (`heldout-gold-04`); A1 emitted 2 `disclose` predictions (`heldout-pred-...-2` duplicate FP on website display).
  2. `RBI-2023-24-55::para-2-v`: Gold expects `prohibit` (`heldout-gold-06`: negative amortisation); A1 emitted `require` (`Elongation of tenor in floating rate loans`) → 1 FN + 1 FP.
  3. `RBI-2023-24-55::para-2-vi`: Gold expects `report` (`heldout-gold-07`: quarterly loan statement); A1 emitted `disclose` → 1 FN + 1 FP.
- **P33 (Threshold failure):** `heldout-gold-12` (`RBI-2023-24-40::annex-para-7`), *"Compromise settlements where the time for payment of the agreed settlement amount exceeds three months shall be treated as restructuring as defined in terms of the Prudential framework on Resolution of Stressed Assets dated June 7, 2019 ."* Gold `{value: 3, unit: "months", comparator: ">"}`; extracted `raw_threshold` & `threshold` `{value: 3, unit: "months", comparator: ">="}`. Lost at Extraction (`a1_extractor.md` Rule 5 omits strict `>`). `c2_double_read` catches this (`threshold_mismatch: (3.0, 'months', '>=') vs [(3.0, 'months', '>')]`).
- **P34 (Audit persistence post-exit):** Fresh Python subprocess opened `storage/audit/r2-verify-20261207T185731Z.db` after driver exit and verified `event_count = 242`, `verify_chain = True`, `13` actors (`A1`, `A2`, `A5`, `A6`, `C1`, `C2`, `C3`, `C4`, `C5`, `Gate`, `Layer4`, `Layer6`, `Orchestrator`), `15` action types.
- **P35 (Model fallback & A1/A2 separation):** Fallback (`poolside/laguna-xs-2.1`) answered twice on `a1` for `D2` retries (both cached hits; `fallback_reason=null` because `Usage` cache entries omit `fallback_reason`). Observed families: `a1 = [minimaxai, poolside]`, `a2 = [nvidia]`; `a1_a2_ever_same_family = False`.
- **P36 (Hardcoded value audit):** Every measurement field in `storage/track_b_run_r2-verify-20261207T185731Z.json` was computed in this run or recorded as `null` with explicit reason (`0` hardcoded measurements).

---

## 4. Test Suite (`pytest -ra`)

- **Result:** **`156 passed in 125.88s`**, `0` failed, `0` skipped.
- **Tests whose expectations or inputs changed in commit `4afd088`:**
  1. `tests/test_contracts/test_contracts.py::test_clause_registry_find_quote_offsets`: Expectation updated from whitespace-collapsed offset `6` to raw `Clause.text` offset `7` after Round 2 D2 fix.
  2. `tests/test_knowledge/test_loader_b6.py::test_b6_loader_to_pipeline_c5_drift_and_change_intent`: Previously passed because `rule_forms=None` silently cloned `circular` into `rule`; updated test input to supply explicit `rule_forms`.
  3. `tests/test_e2e/test_track_b_e2e.py::test_c4_unknown_missing_profile_field_escalates_and_blocks_gap`: Updated stub client setup from shared `mid` slot to separate `a3`/`a4`/`a5` slots after B1/B2.

---

## 5. Closing Observations

### Unaddressed Defects Revealed by This Run (Not Fixed Here)
1. **Unaligned Policy Clause Retrieval in Layer 5:** `HybridIndex.search(ob.subject, k=3, kind=DocType.POLICY)` paired `D1/D3` `ob-1` (`para-4-1::b`, PMEGP collateral-free loan) against `KVB-MSME-POLICY-2026::para-9::h` (MSE pre-payment charges) instead of collateral policy `para-9::a`.
2. **Collateral Prohibition (`para-4-1::a`) Sidelined from Diff:** `D1/D3` `para-4-1::a` (`Rs. 20 lakh` prohibition) diverged from `A2` on `exceptions` in C3, entered `disputed_obligations`, and skipped Layer 5 (`diff_forms`), so it was never diffed against `KVB para-9::a` (`Rs. 10 lakh`).
3. **Paraphrased Conflict Miss (`P29`):** `"Micro and Small Enterprise units floating-rate credit"` (`prohibit`) did not match `"MSE business loans"` (`permit`, `OBL-LEGACY-0042`) because `subject_similarity=0.338 < 0.45` and `topic_token_jaccard=0.2308 < 0.25`.
4. **Live Held-Out Variance & Action/Threshold Misses (`P32`):** Live `A1` produced `13` predictions (`precision=0.7692, recall=0.8333, f1=0.8`) with a duplicate `disclose` on `para-3-vi`, `require` vs `prohibit` on `para-2-v`, `disclose` vs `report` on `para-2-vi`, and `>=` vs `>` on `heldout-gold-12`.
5. **Cached Fallback Reason Dropped (`P35`):** `Usage` in `storage/llm_cache` omits `fallback_reason`, producing `fallback_reason=null` on cached fallback replays (`D2`).
6. **`ChangeIntent` Review Flag Visibility (`P23`):** `ChangeIntent` carries no review attribute of its own; human-review status lives only on `Obligation`, `Finding.verified_by`, `Escalation`, and `can_auto_pass`.

### Deferred Items & JSON Representation
- **Part C (`C2`) — `Gate 2` Phase 2 execution gate:** Deferred; represented as `ChangeIntent.executable == False` with no execution engine.
- **Part D (`D5`) — `src/docintel/api.py` (Track A):** Not present in repo; represented by fixture registries and documented fallbacks.
- **Part A (`A4`) — `a1_extractor.md` Rule 5 strict `>` edit:** Deferred; evidenced by frozen prompt hash `3558b245dea867cdd51afad337f6a4c00a3a1d5a178510f5085404ef490656b9` and `threshold_exact_match=0.0`.

### Contract Change Proposals (Not Approved / Not Applied)
1. **Add `human_review_required: bool = False` (or `review_reasons: list[str]`) to `ChangeIntent`** so downstream UI/executors see review requirements directly on each `ChangeIntent`.
2. **Add `fallback_reason: str | None = None` to `Usage`** so cached replays preserve why a fallback model answered (`P35`).
3. **Add a Layer 5 policy-matching topic guard** after `policy_index.search()` before passing `(circ_form, pol_form, rule_form)` to `diff_forms()`.

### Single Result Least Confident Is Correct (and Why)
**Result:** `D1` and `D3` `F-001` (`para-4-1::b`, PMEGP collateral-free loan) three-way diff (`circular_vs_policy = 8`, `policy_vs_rule = 6`).  
**Why:** Although `diff_forms()` executed accurately on its inputs, Layer 5 `HybridIndex` retrieval paired a **PMEGP collateral-free loan** circular clause (`para-4-1::b`) with an **MSE pre-payment charges** policy clause (`KVB-MSME-POLICY-2026::para-9::h`), while the circular's main MSE collateral prohibition (`para-4-1::a`, Rs. 20 lakh) failed C3 on an `exceptions` mismatch and skipped Layer 5 diff altogether. Thus `F-001`'s `policy_vs_rule_drift` intents reflect a mismatched policy clause pair rather than a true policy drift on PMEGP collateral.
