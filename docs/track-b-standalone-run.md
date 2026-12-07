# Track B Standalone Test Run Report

- **Run ID:** `standalone-20261207T090359Z`
- **Fixture Set:** `standalone_v1`
- **Flow Fixes Committed:** `true`
- **Run Mode:** `LIVE_NIM`
- **Wall Clock:** `3260.89s`
- **Raw JSON Output:** `storage/track_b_standalone_run.json`

## 1. Cross-Track Contract Findings (`enum_definitions` & `contract_mismatches`)

### `src/contracts/enums.py` Enum Definitions

| Enum | Members & Values |
| :--- | :--- |
| `SourceKind` | `NATIVE = "NATIVE"`, `OCR = "OCR"` |
| `DocType` | `CIRCULAR = "CIRCULAR"`, `POLICY = "POLICY"`, `RULE_EXPORT = "RULE_EXPORT"` |
| `RelationKind` | `NEW = "NEW"`, `AMENDED = "AMENDED"`, `SUPERSEDING = "SUPERSEDING"`, `UNKNOWN = "UNKNOWN"` |

> **Critical Cross-Track Defect:** `SourceKind` in `src/contracts/enums.py` defines uppercase values (`"NATIVE"`, `"OCR"`), whereas `INTERFACE_CONTRACT.md` specifies lowercase values (`"native"`, `"ocr"`). Per Amendment 1 §1, `src/contracts/enums.py` was not modified; load-time transformation `T1` was applied and declared below.

### Authorised Load-Time Transformations (`contract_mismatches`)

| Fixture | Field | Fixture Value | Contract Expects | Transformation | Resolved in Code |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `active_obligations.json` | `confidence -> min_confidence` | `1.0` | `min_confidence` | `T4` | `false` |
| `active_obligations.json` | `verified_by` | `null` | `verified_by in {'maker_checker', 'human'}` | `T3` (`'human'`) | `false` |
| `registry_kvb_policy.json` | `clauses[].fragments[].source` | `"native"` | `"NATIVE"` (`SourceKind.NATIVE.value`) | `T1` | `false` |
| `registry_rbi_legacy_prepay.json` | `clauses[].fragments[].source` | `"native"` | `"NATIVE"` (`SourceKind.NATIVE.value`) | `T1` | `false` |
| `registry_rbi_amendment.json` | `clauses[].fragments[].source` | `"native"` | `"NATIVE"` (`SourceKind.NATIVE.value`) | `T1` | `false` |
| `registry_rbi_ucb.json` | `clauses[].fragments[].source` | `"native"` | `"NATIVE"` (`SourceKind.NATIVE.value`) | `T1` | `false` |
| `registry_rbi_amendment_ocr.json` | `clauses[].fragments[].source` | `"ocr"` | `"OCR"` (`SourceKind.OCR.value`) | `T1` | `false` |
| `rule_repository.json` | `rules[] -> NormalisedForm` | rule dict with `dsl`/`threshold`/`linked_policy_clause` | `NormalisedForm` (no rule normaliser implemented in `src/`) | `none` (`rule_forms={}`) | `false` |

## 2. Model Configuration & Resolution

| Slot | Configured | Fallback | Temperature | Resolved | Family |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `a1` | `minimaxai/minimax-m3.1-flash` | `mistralai/mistral-large-4-1t-a52b` | `0.0` | `null` | `null` |
| `a2` | `moonshotai/kimi-k3.1-pro` | `nvidia/nemotron-3-ultra-550b-a55b` | `0.0` | `null` | `null` |
| `a5` | `nvidia/nemotron-3-ultra-550b-a55b` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | `0.0` | `null` | `null` |
| `mid` | `minimaxai/minimax-m3.1-flash` | `nvidia/nemotron-3.5-lightning-30b-a3b` | `0.0` | `null` | `null` |

- `a1_a2_same_family`: `null` (all 4 document runs blocked at Layer 3 with `escalations=['technical']` before `llm_records` recorded a completed call).

## 3. Isolation & Gate Checks (`checks`)

- **Isolation (`P1`–`P3`):**
  - `pack_byte_identical`: `true` (`pack_diff_first_200`: `null`)
  - `registry_clause_count`: `7`, `pack_clause_count`: `7`, `pack_covers_full_set`: `true`
  - `banned_tokens_found`: `[]`
  - `scope_violation_raised`: `true` (`scope_violation_type`: `ScopeViolation`)
- **C1 Grounding (`P4`):**
  - `grounded_a1`: `0`, `rejected_a1`: `0`, `grounded_a2`: `0`, `rejected_a2`: `0`, `ran_on_a2`: `false`, `retries_after_rejection`: `0`
  - Variants: `exact=true`, `whitespace=true`, `lowercase=false`, `dash=false`, `reworded=false`
- **C3 Consistency (`P5`):**
  - `identical_sets_agree`: `true`
  - `lakh_vs_grouped_agree`: `true`, `seven_point_five_lakh_canonical`: `750000.0`
  - `twenty_vs_twentyfive_conflict`: `true`
  - `extra_obligation_detected`: `true`
  - `retry_ceiling_observed`: `2`
- **C4 Applicability & Safety (`P6`–`P8`):**
  - `injection_outcome`: `"UnsafePredicateError: Disallowed AST node: Call"`
  - `injection_executed`: `false`
  - `d1_vs_d4`: `[]`
  - `ocr_gating`: all fields `null` (`d1_applicability`, `d1_can_auto_pass`, `d3_applicability`, `d3_can_auto_pass`, `d3_requires_human_verification`)

## 4. Document Runs (`D1`–`D4`)

| Doc | Registry | Profile | Extracted | Grounded | Conflicts | ChangeIntents | Findings | Debate Ran | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `D1` | `registry_rbi_amendment.json` | `bank_profile.json` | `0` | `0` | `0` | `0` | `0` | `false` | `blocked=True, escalations=['technical'], c1_events=0, c3_events=0` |
| `D2` | `registry_rbi_ucb.json` | `bank_profile.json` | `0` | `0` | `0` | `0` | `0` | `false` | `blocked=True, escalations=['technical'], c1_events=0, c3_events=0` |
| `D3` | `registry_rbi_amendment_ocr.json` | `bank_profile.json` | `0` | `0` | `0` | `0` | `0` | `false` | `blocked=True, escalations=['technical'], c1_events=0, c3_events=0` |
| `D4` | `registry_rbi_amendment.json` | `bank_profile_incomplete.json` | `0` | `0` | `0` | `0` | `0` | `false` | `blocked=True, escalations=['technical'], c1_events=0, c3_events=0` |

- For all 4 documents, `conflict_check_ran_before_diff` was `true`, `triggers_evaluated` was `["UNKNOWN", "is_high_impact", "len(exceptions)>=2"]`, and `conflict_blocked_change_intent` / `drift_reported_separately` / `deadline_status` / `sla_tier` / `ruling` / `confidence` were `null`.

## 5. Index, Governance, Operations, Maker-Checker Deltas & Gold Benchmark

- **Index:** `documents_indexed=2`, `chunks_indexed=6`, `backend="SQLite FTS5 + vector RRF"`, `embedding_model="ollama:bge-m3"`, `embeddings_local=true`. Top-3 for `collateral` query:
  1. `KVB-MSME-POLICY-2026::para-9::a` (`0.0325`)
  2. `KVB-MSME-POLICY-2026::para-9::b` (`0.0323`)
  3. `KVB-MSME-POLICY-2026::para-10::a` (`0.0161`)
- **Governance:** `decision_1_events=0`, `decision_2_events=0`, `events_are_separate=false`, `correction_created_new_version=false`, `correction_created_gold_entry=false`, `audit_event_count=0`, `verify_chain_before_tamper=true`, `verify_chain_after_tamper=true`, `update_delete_revoked=false` (verified by executing SQL `UPDATE` and `DELETE` directly against `audit_events`; both raised `sqlite3.DatabaseError` via triggers).
- **Operations:** `llm_calls=0`, `cache_hits=0`, `http_429_count=0`, `limiter_scope="account_wide"`, `wall_clock_seconds=3260.89`, `offline_run_completed=false`, `offline_external_calls_attempted=0`, `offline_output_matches_online=false`.
- **Maker-Checker Deltas (`before -> after`):**
  - `agreement_rate`: `1.0 -> null`
  - `only_in_a1`: `0 -> null`
  - `only_in_a2`: `0 -> null`
  - `retries_used`: `0 -> null`
  - `escalations`: `0 -> 1`
  - `before_values_available`: `true`
- **Gold Benchmark:** `run_id="b10-real-a1-20261207T070301Z"`, `precision=1.0`, `recall=1.0`, `f1=1.0`, `threshold_exact_match=1.0`, `moved_since_last_run=false`, `previous_run_id="b10-real-a1-20261206T154942Z"`.

## 6. Notes

1. `rule_repository.json` has 3 rules, but no `rule_to_normalised()` normaliser exists in `src/checks/c5_diff.py` (only `obligation_to_normalised`). Per Amendment 1 §3, `NormalisedForm` objects were not hand-constructed; Layer 5 ran with empty `rule_forms={}`.
2. `P19` replay failed: `RuntimeError: CACHE MISS in replay mode: slot=a1 key=d38d8f8e346a4c5e8d6d975da9660d8c5caba97693958803410bbda97305cfd7`.
3. `P14` active conflict check (`KVB para-9::h` vs `OBL-LEGACY-0042`): `conflicts=['Action conflict with in-force obligation OBL-LEGACY-0042: prohibit vs permit']`.
4. `P16` governance ran on synthetic fallback because `D1` produced `0` findings.
