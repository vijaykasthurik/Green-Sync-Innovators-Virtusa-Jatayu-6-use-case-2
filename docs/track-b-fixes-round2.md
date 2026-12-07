# Track B — Round 2 Fixes (`track-b/fix-round-2`)

**Branch:** `track-b/fix-round-2` (branched from `track-b/fix-layer3-flow`)  
**Standalone Run Output:** `storage/track_b_standalone_run_standalone-r2-20261207T180158Z.json`  
**Audit DB:** `storage/audit/standalone-r2-20261207T180158Z.db`  
**RunStore Dir:** `storage/runs/standalone-r2-20261207T180158Z/`  

---

## 1. Summary of Changes & Files Modified

### Part A — Truthful Metrics & Missing-Input Semantics
- **A1 (Policy normalisation & fail-closed comparisons):**
  - Added `extract_policy_forms()` in `src/knowledge/loader.py`, reusing `A1Extractor` + `C1` `ground()` to convert a bank policy `ClauseRegistry` (`KVB-MSME-POLICY-2026`, 5 clauses) into `dict[str, NormalisedForm]`.
  - Updated `ComparisonStatus` and `DiffReport` (`circular_vs_policy_status`, `circular_vs_rule_status`, `policy_vs_rule_status`) in `src/checks/c5_diff.py` so missing inputs emit `"not_compared_missing_circular"`, `"not_compared_missing_policy"`, `"not_compared_missing_rule"`, `"not_compared_missing_both"`, or `"skipped"` instead of empty lists `[]`.
  - Removed the silent fallback in `src/orchestrator/pipeline.py` that cloned `circ_form` when `policy_forms` or `rule_forms` lacked a match; `orch.run()` now passes `None` directly to `diff_forms()`.
  - Updated `storage/run_standalone_probes.py` to extract `policy_forms` via `extract_policy_forms(reg_kvb, ...)` and pass them into D1–D4 and P19 replay, serializing non-`"compared"` diffs as `null` alongside explicit status strings.
- **A2 (Eliminate hardcoded/unmeasured literals):**
  - Removed hardcoded `before: 1.0/0` in `maker_checker_deltas`, hardcoded `moved_since_last_run: False` / `previous_run_id`, hardcoded `conflict_check_ran_before_diff: True`, hardcoded `debate.triggers_evaluated`, and hardcoded `http_429_count: 0` in `storage/run_standalone_probes.py`.
  - Added `Layer4/debate_trigger_eval` audit events in `src/orchestrator/pipeline.py` recording the exact triggers evaluated per obligation; `run_standalone_probes.py` now reads `triggers_evaluated` and `conflict_check_ran_before_diff` directly from `AuditLog` events.
- **A3 (Agreement-rate denominator & global C1/C3 scopes):**
  - Added `a1_count`, `a2_count`, `matched_count`, and `agreed_count` to `C3` `compare` audit payloads in `src/orchestrator/machine.py`.
  - Updated `storage/run_standalone_probes.py` to aggregate `checks.c1` globally across D1–D4 (with `per_document` breakdown) and compute `obligation_agreement_rate` over final-pass obligations across all 4 documents (`agreed_obligations / max(a1_count, a2_count)`), alongside `retry_attempt_agreement_rate` and `per_document_c3`.
- **A4 (Held-out benchmark visibility & §A4 root-cause diagnosis):**
  - Replaced misleading top-level `gold_benchmark` in `storage/run_standalone_probes.py` with `held_out_benchmark` (loading `evaluation/held_out/rbi/held_out_eval_run.json`, `computed_from_this_run: false`) and `prior_in_sample_gold_artifact` (`tests/fixtures/gold/a1_real_eval_run.json`, explicitly marked stale/in-sample).
  - Diagnosed `heldout-gold-12` without modifying `src/agents/prompts/a1_extractor.md` (see Section 5).
- **A5 (Finding-level diff & ChangeIntent parity):**
  - Updated `storage/run_standalone_probes.py` to emit `diffs` (one entry per `Finding`, with each `ChangeIntent` attached directly alongside its `DiffReport`) and aggregate document-level `diff` across all findings rather than truncating to `findings[0]`.

### Part B — Model Families, `UNKNOWN` Debate Ordering, & Disputed Obligations
- **B1 (Distinct A3 and A4 model families):**
  - Split `[mid]` in `config/models.toml` into `[a3]` (`minimaxai/minimax-m3.1-flash`, fallback `poolside/laguna-xs-2.1`) and `[a4]` (`poolside/laguna-xs-2.1`, fallback `nvidia/nemotron-3.5-super-vl-120b-a12b`), keeping `[mid]` for `A6GapAnalyst`.
  - Updated `load_model_configs()` in `src/agents/base.py` to assert `model_family(a3) != model_family(a4)`.
  - Updated `A3Advocate` (`slot = "a3"`), `A4Challenger` (`slot = "a4"`), `scripts/track_b_e2e.py`, `scripts/maadu_check_models.py`, and `storage/run_standalone_probes.py`.
- **B2 (`UNKNOWN` applicability runs A3 -> A4 -> A5 debate before escalation):**
  - Reordered `src/orchestrator/pipeline.py` so `should_trigger_debate()` and `run_debate()` execute before appending the `unknown_data` `Escalation` and `continue`-ing on `app.value == "UNKNOWN" and app.missing_fields`.
- **B3 (Unresolved Layer 3 disagreements route to debate & Findings):**
  - Added `disputed_obligations` population in `src/orchestrator/machine.py` (preserving unique `(clause_id, action, quote)` obligations from `only_in_a1`, `only_in_a2`, and `field_conflicts`).
  - Updated `src/orchestrator/pipeline.py` to evaluate C4 applicability, run `A3 -> A4 -> A5` debate with `has_l3_disagreement=True`, and emit Findings (tagged with conflict notice `"Layer 3 A1 vs A2 disagreement exceeded retry ceiling"`) for every disputed obligation instead of dropping them.

### Part C — Deterministic Checks & Gating
- **C1 (C2 numeric threshold double-read):**
  - Added `src/checks/c2_double_read.py` (`extract_independent_thresholds()`, `double_read_threshold()`) and wired it into `src/orchestrator/pipeline.py` prior to Layer 4/5. Mismatches emit `C2/number_double_read` audit events, set `ob.requires_review = True` (blocking auto-pass), and raise a `C2` `Escalation`.
- **C2 (Explicit gate status):**
  - Emitted `gates.gate_1` (`implemented: true, finding_decisions_persisted: true, enforces_gate_state_transitions: false`) and `gates.gate_2` (`implemented: false, status: "not_implemented_phase2_deferred"`) plus per-finding `decision_1`/`decision_2` in `storage/run_standalone_probes.py`.
- **C3 (`can_auto_pass` enforces C4 applicability, OCR/scanned, and review flags):**
  - Updated `can_auto_pass()` and `requires_human_verification()` in `src/checks/c4_applicability.py` to reject `applicability.value != "TRUE"`, `ob.requires_review`, and `clause.needs_human_review`. Fixed `storage/run_standalone_probes.py` to pass `applicability` (reconstructed from C4 audit event when escalated early) and `clause`.
- **C4 (`check_conflicts` paraphrase & domain matching):**
  - Updated `check_conflicts()` in `src/checks/c5_diff.py` with `_subjects_conflict_compatible()`, reusing C3 subject token/sequence similarity + actor equivalence alongside topic-alignment overlap so paraphrased MSE subjects match while unrelated domains do not.
- **C5 (`ChangeIntent.risk_score` populated):**
  - Updated `src/orchestrator/pipeline.py` to propagate `compute_risk_score(ob, diff, record)` into every `ChangeIntent.risk_score` while keeping `executable: Literal[False] = False`.

### Part D — Contracts & Track A Boundary
- **D1 (`extra="forbid"` & quality flags):** Added `ConfigDict(extra="forbid")` across `TextFragment`, `Clause`, `ClauseRegistry`, `ContextPack`, `DocumentRecord`, `Obligation`, `Envelope`; added `groundable`, `low_confidence`, `lexical_doubt` on `TextFragment` (`src/contracts/fragment.py`) and `requires_review` on `Clause`/`Obligation`; updated `src/checks/c1_grounding.py` to reject quotes hitting `groundable=False` fragments with `reason="fragment_not_groundable"`.
- **D2 (Raw `char_offset`):** Updated `ClauseRegistry.find_quote()` in `src/contracts/clause.py` with `_normalise_ws_with_map()` and `find_quote_spans()` so `char_offset` points into raw `clause.text` rather than whitespace-collapsed text.
- **D3 (`TextFragment` invariants):** Enforced via `@model_validator` in `src/contracts/fragment.py` (`NATIVE` requires `confidence == 1.0` & `ocr_engine is None`; `OCR` requires `confidence < 1.0` & non-empty `ocr_engine`).
- **D4 (Lowercase enums):** Set `DocType` and `RelationKind` string values to lowercase in `src/contracts/enums.py` (`SourceKind` stays lowercase; `PageBucket` stays uppercase).
- **D5 (Track A fallback documentation):** Updated `docs/track-b.md` §8 item 1 explicitly naming `load_policy()` / `process_document()` and `_default_pack_builder()` / `build_context_pack()` as fallbacks until `src/docintel/api.py` lands.

### Part E — Identity Blindness & Provenance Tracking
- **E1 (A2 identity blindness):** Stripped `_IDENTITY_META_KEYS` (`document_id`, `circular_no`, `pack_id`, `storage_path`, `pdf_sha256`) from `A2BlindVerifier.run()`'s `DOCUMENT META` prompt payload (`src/agents/a2_verifier.py`).
- **E2 (`model_used` & call log):** Added `model_used` on `ExtractedObligation`, `Obligation`, `ChangeIntent`, and `advocate_model`/`challenger_model`/`adjudicator_model` on `DebateResult`; updated `_StrictTrackingClient.complete` in `scripts/track_b_e2e.py` to log `configured_model` and `used_fallback`; serialized `llm_call_log` in `storage/run_standalone_probes.py`.

### Part F — Persistence, Non-Overwriting Outputs, & Git Hygiene
- **F1 (Persistent audit & RunStore):** `storage/run_standalone_probes.py` now writes real run audit events to `storage/audit/<run_id>.db` (`242` verified events for `standalone-r2-20261207T180158Z`) and persisted `TrackBRunResult` snapshots to `storage/runs/<run_id>/`, isolating P16/P17 tamper probes to `*_gov_probe.db` (`probe_type: "p16_p17_synthetic_probe"`).
- **F3 (Unique standalone run paths):** Outputs save to `storage/track_b_standalone_run_<run_id>.json` without overwriting `storage/track_b_standalone_run.json` or `storage/track_b_standalone_run_fixed.json`.

---

## 2. Tests Added / Updated & Verification

- **`tests/test_e2e/test_track_b_round2_fixes.py` (10 tests, added):** Covers A1 missing-policy guard & `extract_policy_forms`, A5/C5 diff-intent parity & `risk_score`, B1 `a3 != a4` family validator, B3 L3 disagreement debate & E2 model tracking, C2 `"exceeds three months"` double-read mismatch, C3 `can_auto_pass` gating, C4 `check_conflicts` paraphrase & domain separation, D1–D4 contract/enum/offset guards, and E1 `A2` prompt identity stripping.
- **`tests/test_contracts/test_contracts.py` (updated):** Adjusted raw `find_quote` offset expectation (`6 -> 7`) for D2 and added extra-field, `TextFragment` invariant, and enum-casing assertions.
- **`tests/test_e2e/test_track_b_e2e.py` (updated):** Wired separate `a3`/`a4`/`a5` clients in `test_c4_unknown_missing_profile_field_escalates_and_blocks_gap` for B1/B2.
- **`tests/test_knowledge/test_loader_b6.py` (updated):** Supplied explicit `rule_forms` in `test_b6_loader_to_pipeline_c5_drift_and_change_intent` because missing `rule_forms` is no longer silently cloned from the circular.

---

## 3. Real-Fixture Before / After (`standalone-fixed-20261207T160527Z` vs `standalone-r2-20261207T180158Z`)

| Metric / Probe | Round 1 (`standalone-fixed-20261207T160527Z`) | Round 2 (`standalone-r2-20261207T180158Z`) |
| --- | --- | --- |
| Policy normalisation (`KVB-MSME-POLICY-2026`) | Not executed (`policy_forms = {}`) | `5/5` clauses extracted, `0` rejected |
| D1 `circular_vs_policy` | `0` entries (`[]`, silent circular clone) | `8` entries (`status="compared"`) |
| D1 `circular_vs_rule` vs `policy_vs_rule_DRIFT` | Identical (`3` and `3`) | Distinct (`8` vs `6` entries) |
| D2 (`FALSE`) / D4 (`UNKNOWN`) diff fields | `[]` (indistinguishable from agreement) | `null` (`status="skipped"`) |
| D1 obligations / findings / intents / debates | `2` / `2` / `4` / `0` | `2` / `6` / `6` / `4` |
| D2 obligations / findings / intents / debates | `1` / `1` / `0` / `0` | `1` / `2` / `0` / `1` |
| D3 obligations / findings / intents / debates | `3` / `3` / `6` / `0` | `2` / `6` / `6` / `4` |
| D4 obligations / findings / intents / debates | `2` / `0` / `0` / `0` | `2` / `4` / `0` / `6` |
| `can_auto_pass` `[D1, D2, D3, D4]` | `[True, True, False, True]` | `[True, False, False, False]` |
| `checks.c1` A1 / A2 grounded counts | `12` / `12` (D4-only loop var) | `41` / `66` (global across D1–D4) |
| `checks.c2` double-read | Not present | `7/7` D1–D4 agree + catches `heldout-gold-12` |
| `maker_checker_deltas.before` | Hardcoded `1.0` / `0` | `null` (explicitly unmeasured single run) |
| `agreement_rate` | `0.0` (0/3 D1 retry attempts) | `0.3182` (`7/22` final obligations D1–D4) |
| `a3` vs `a4` model families | Shared `mid` (`minimaxai` == `minimaxai`) | `minimaxai` (`a3`) != `poolside` (`a4`) |
| `gold_benchmark` / `held_out_benchmark` | In-sample `1.0` + hardcoded `moved=False` | Held-out `0.8333` F1 / `0.0` thresh surfaced |
| Offline replay (`P19`) | Passed | Passed (`0` ext calls, matches online) |
| Real run audit DB | Discarded (`TemporaryDirectory`) | `storage/audit/standalone-r2-20261207T180158Z.db` (`242` events, verified) |

---

## 4. Metric-Definition Movements vs Behavior Changes

1. **`agreement_rate` (`0.0` -> `0.3182`):** Definition changed from *"agreed C3 attempts / total C3 attempts on D1"* (`0/3`) to *"agreed final-pass obligations / max(a1_count, a2_count) across D1–D4"* (`7/22`). `retry_attempt_agreement_rate` remains `0.0` (`0/12`).
2. **`checks.c1` counts (`12/12` -> `41/66`):** Previously reported only the last loop iteration (`D4`); now aggregates all C1 events across D1–D4 with per-document breakdown (`D1: 11/18, D2: 8/12, D3: 11/18, D4: 11/18`).
3. **Finding & debate counts (`D1: 2->6 findings, 0->4 debates`, `D4: 0->4 findings, 0->6 debates`):** Driven by B2 (`UNKNOWN` triggers debate before escalating) and B3 (unresolved Layer 3 A1-vs-A2 disagreements now route to `A3 -> A4 -> A5` debate and surface in Findings rather than being dropped).
4. **D3 extracted count (`3` -> `2`):** Now matches D1 (`2` obligations). Earlier `D3` had drifted due to OCR fixture prompt differences (`a2` prompt had identity metadata stripped in E1 as well).
5. **D2 & D4 `can_auto_pass` (`True` -> `False`):** Driven by C3 (`can_auto_pass` now rejects `FALSE` and `UNKNOWN` applicability).

---

## 5. §A4 `heldout-gold-12` Threshold Root-Cause Analysis (`a1_extractor.md` Untouched)

- **Case:** `heldout-gold-12` (`RBI-2023-24-40::annex-para-7`) in `evaluation/held_out/rbi/held_out_gold.json#L184-L199` and `evaluation/held_out/rbi/held_out_eval_run.json#L422-L445`.
- **Quote:** *"Compromise settlements where the time for payment of the agreed settlement amount exceeds three months shall be treated as restructuring as defined in terms of the Prudential framework on Resolution of Stressed Assets dated June 7, 2019 ."*
- **Gold:** `{"value": 3, "unit": "months", "comparator": ">"}`
- **A1 Prediction (`raw_threshold` & `threshold`):** `{"value": 3, "unit": "months", "comparator": ">="}` (`threshold_exact_match: 0.0`, `0/1`).
- **Diagnosis:** **Extraction defect** (neither normalisation nor gold-label error). `src/agents/prompts/a1_extractor.md#L19-L22` Rule 5 explicitly documents comparators `==`, `<=`, and `>=` only, omitting strict `>` (*"exceeds"*, *"more than"*, *"above"*). Notice that our new `C2` (`src/checks/c2_double_read.py`) independently parses `"exceeds three months"` -> `>` and flags `"C2 threshold mismatch: extractor=(3.0, 'months', '>=') vs independent_double_read=[(3.0, 'months', '>')]"` as verified in `checks.c2.heldout_gold_12_probe`. Per §A4, `a1_extractor.md` remains unmodified in Round 2 so Round 3 prompt adjustments remain measured against the baseline.

---

## 6. Operational & Model Reliability Observations (`E2`)

- **Request Timeout & Model Latency (`src/agents/client.py`, `config/models.toml`):**
  - `minimaxai/minimax-m3.1-flash` (`a1`, `a3`, `mid`) often emits lengthy reasoning traces (up to ~88–134s per call in NIM cache logs), occasionally crossing the old `90.0s` HTTP timeout during C3 retry passes; raised client timeout to `100.0s`.
  - During the live probe session, `nvidia/nemotron-3-ultra-550b-a55b` timed out >20s even on minimal pings while `nvidia/nemotron-3.5-super-vl-120b-a12b` (`~0.5–57s`) and `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` (`~11–14s`) succeeded reliably. Standalone run `standalone-r2-20261207T180158Z` executed `[a5]` on `nvidia/nemotron-3.5-super-vl-120b-a12b` (falling back to `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` on 2 calls), and `config/models.toml` retains `[a5] = nvidia/nemotron-3-ultra-550b-a55b` -> `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` to preserve the existing adjudicator routing spec asserted by `tests/test_checks/test_c4_and_debate.py`.
  - In `standalone-r2-20261207T180158Z`: `106` total LLM records (`61` cache hits, `45` external calls, `poolside/laguna-xs-2.1` used cleanly on `a4` with `0` fallbacks and `a1` used `poolside` fallback cleanly on retry failures).

---

## 7. Deferred Items & Contract Change Proposals

- **Deferred Items:**
  - **Gate 2 (Phase 2 execution gate):** Explicitly out of scope (`ChangeIntent.executable` remains `Literal[False]`, reported as `gates.gate_2.implemented: false`).
  - **Track A ingestion endpoint (`src/docintel/api.py`):** Still not present in repository; Track B retains fallback seams (`load_policy` and `_default_pack_builder`) documented in `docs/track-b.md`.
  - **`a1_extractor.md` Rule 5 strict `>` fix:** Deferred per §A4 instruction so held-out prompt hash remains frozen until next evaluation round.
- **Contract / Schema Observations:**
  1. `ClauseRegistry.find_quote()` (`D2`): `char_offset` now returns the raw index inside `Clause.text` rather than `_normalise_ws(Clause.text)`. Track A/UI consumers slicing `clause.text[ob.char_offset:]` now align directly.
  2. `Obligation` & `TextFragment`: Added additive provenance fields (`TextFragment.groundable`, `low_confidence`, `lexical_doubt`; `Clause.requires_review`; `Obligation.requires_review`, `Obligation.model_used`) with `ConfigDict(extra="forbid")` across all contracts.
  3. `DiffReport`: Added explicit status fields (`circular_vs_policy_status`, `circular_vs_rule_status`, `policy_vs_rule_status`) using `ComparisonStatus` so Track A/UI layers never confuse uncompared/missing inputs with empty diff agreements.
