# Track B — Root Cause Investigation and Test Execution Audit

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Branch / HEAD Audited:** `track-b/fix-layer3-flow` @ `b029db1a4baa2d9a0c8eb498dcfb21b3a31e2ff8`  
**Measurement Run Audited:** `trackb-meas-20261207T070232Z` (`storage/track_b_run.json`, `docs/track-b-run.md`)  
**Audit Date:** 2026-12-07

---

## 1. Executive Conclusion

The incomplete Track B measurement results stem from **multiple distinct causes** rather than a single defect:

1. **Track B Implementation Defects (`TRACK_B_IMPLEMENTATION_DEFECT`):**
   - `C3` (`src/checks/c3_comparator.py:105-106`) matches A1 and A2 obligations using `SequenceMatcher` on `subject` (`sim >= 0.45`). After `a1_extractor.md` was tuned to emit object-specific subjects while `a2_blind_verifier.md` continued emitting actor-level subjects (`"Banks"` / `"bank"`), `C3` failed to pair identical obligations (`0.07` and `0.12` similarity), producing `agreement_rate = 0.0` (`only_in_a1 = 3`, `only_in_a2 = 2`) and halting Layer 3.
   - `PipelineMachine.run_layer3()` (`src/orchestrator/machine.py:327`) lacks `try ... except AgentError:` around the C3 retry `self.a1.run(batch, disagreement_hint=summary)` call, causing an unhandled `AgentError` crash instead of `BLOCKED` escalation when NIM timed out during `task-2090`.
2. **Missing Track A Inputs (`MISSING_TRACK_A_INPUT`):**
   - `tests/fixtures/registries/` contains only 2 synthetic fixtures (`kvb_msme_policy_synthetic.registry.json` and `rbi_prepayment_charges_synthetic.registry.json`). Real Track A registries, Document 1 (`RBI/2025-26/206` MSME amendment), Document 2 (`RBI/2026-27/40` UCB circular), and Document 3 (rasterised MSME amendment) do not exist.
3. **Measurement Runner Defects (`MEASUREMENT_RUNNER_DEFECT`):**
   - `storage/run_track_b_probes.py` coupled `P14` (conflict ordering) to live `A1`/`A2` NIM execution, so the Layer 3 halt prevented `P14` from reaching Layer 5, and `P21` was run separately and merged into `storage/track_b_run.json`.
4. **Model / Provider Issue (`MODEL_PROVIDER_ISSUE`):**
   - `a2` primary model `moonshotai/kimi-k3.1-pro` failed on NVIDIA NIM and fell back to `nvidia/nemotron-3-ultra-550b-a55b` (which is also `a5` primary in `config/models.toml`).

---

## 2. Probe Execution Audit (`P1`–`P21`)

| Probe | Category | Execution Attempted | Completed | Evidence Available | Reason Incomplete / Classification |
|---|---|---|---|---|---|
| **P1** | Model / Config | Yes | Yes | `track_b_run.json` `models` + `llm_records` | Complete (`a2` fell back to `nemotron-3-ultra`) |
| **P2** | Independent Component | Yes | Yes | `pack_byte_identical: true` | Complete |
| **P3** | Independent Component | Yes | Yes | `registry_clause_count: 2`, `pack_clause_count: 2` | Complete |
| **P4** | Independent Component | Yes | Yes | `banned_tokens_found: []` | Complete |
| **P5** | Independent Component | Yes | Yes | `scope_violation_raised: true` (`ScopeViolation`) | Complete |
| **P6** | Live Pipeline | Yes | Yes | `grounded_a1=8, grounded_a2=6, ran_on_a2=true` | Complete (from `l3_machine` live probe) |
| **P7** | Independent Component | Yes | Yes | `c1.variants` (`exact/ws=True`, others `False`, `retries=0`) | Complete |
| **P8** | Independent Component | Yes | Yes | `c3` synthetic pair outputs + `retry_ceiling=2` | Complete |
| **P9** | Independent Component | Yes | Yes | `UNKNOWN`, `missing_fields=["offers_cgtmse_cover"]` | Complete |
| **P10** | Independent Component | Yes | Yes | `UnsafePredicateError: Disallowed AST node: Call` | Complete |
| **P11** | Independent Component | Yes | Yes | `TRUE`, `requires_human_verification=True`, `can_auto_pass=False` | Complete |
| **P12** | Live Pipeline | Partial | No | `documents[0]` (`0` verified obs, `0` findings) | Halted at Layer 3 on A1/A2 disagreement; Docs 2–4 registries absent (`MISSING_TRACK_A_INPUT`) |
| **P13** | Live Pipeline | Partial | No | `diff` lists empty `[]`, `drift_reported_separately: null` | Halted at Layer 3 before Layer 5 diff (`TRACK_B_IMPLEMENTATION_DEFECT` + `MISSING_TRACK_A_INPUT`) |
| **P14** | Independent / Coupled | Yes | Failed to reach L5 | `conflict_blocked_change_intent: false`, `actions=[...,'pipeline_halted']` | Runner coupled `P14` to live A1/A2 instead of deterministic adapters (`MEASUREMENT_RUNNER_DEFECT`) |
| **P15** | Live Pipeline | Partial | No | `debate.ran: false`, `triggers_evaluated` | Halted at Layer 3 before Layer 4 debate |
| **P16** | Governance / DB | Yes | Yes | `decision_1_events=1`, `decision_2_events=1`, `v2=True`, `gold=True` | Used `off_res` finding because `live_res.findings` was empty |
| **P17** | Governance / DB | Yes | Yes | `verify_chain` `True -> False`, `UPDATE/DELETE` blocked by SQLite triggers | Complete |
| **P18** | Operational | Yes | Yes | `llm_calls=6, cache_hits=6, http_429=0, wall=0.07s` | Cached from prior live NIM call (`MIXED`) |
| **P19** | Operational | Yes | Yes | `offline_run_completed=True, ext=0, matches_online=True` | Complete (`--mode replay` matched `live_res` halted state) |
| **P20** | Live Pipeline | Yes | Yes | `before` vs `after` (`1.0 -> 0.0`, `only_in_a2: 0 -> 2`, `retries=2`, `esc=1`) | Complete |
| **P21** | Gold Benchmark | Yes | Yes | `b10-real-a1-20261207T070301Z` (`P=R=F1=1.0`, `Thr=5/5`, `CACHE_HIT`) | Run separately via `scripts.run_b10_real_a1_eval` and merged into JSON |

---

## 3. Track B Implementation Findings

### Finding 3.1 — C3 Subject Similarity Mismatch Between Prompted A1 and Prompted A2
- **Component:** `C3` Comparator (`src/checks/c3_comparator.py`)
- **Lines:** `103–108` (`if sim >= 0.45 and sim > best_score`)
- **Actual Behaviour:** `compare()` requires `SequenceMatcher` ratio `>= 0.45` on `subject` to pair obligations sharing `(clause_id, action)`. On `rbi_prepayment_charges_synthetic`, cached A1 output (`minimax-m3.1-flash`) emitted `subject = "Pre-payment charges on floating rate term loans sanctioned to Micro and Small Enterprises (MSEs)"` and `"This circular"`, whereas cached A2 output (`nemotron-3-ultra`) emitted `subject = "Banks"` and `"bank"`. Similarity scored `~0.07` and `~0.12` (both `< 0.45`), producing `matched = []`, `only_in_a1 = 3`, `only_in_a2 = 2`, `agreement_rate = 0.0`, 2 retries, and a Layer 3 halt—even though both models agreed on `prohibit` (`5,000,000 INR <=`) and `disclose`.
- **Expected Contract:** Obligations describing the same regulatory duty in the same clause with the same action should be compared by substance rather than failing solely because one prompt puts the actor in `subject` (`"Banks"`) and the other puts the regulated object (`"Pre-payment charges..."`).
- **Classification:** `TRACK_B_IMPLEMENTATION_DEFECT` (prompt/comparator contract mismatch).

### Finding 3.2 — Unhandled `AgentError` on C3 Retry in `PipelineMachine`
- **Component:** Layer 3 State Machine (`src/orchestrator/machine.py`)
- **Lines:** `327` (`a1_obs.extend(self.a1.run(batch, disagreement_hint=summary))`)
- **Actual Behaviour:** Unlike the initial `A1` call (`L201–224`) and `A2` calls (`L254–285`), the C3 retry call to `self.a1.run(...)` at `L327` is not wrapped in `try ... except AgentError:`. When NIM timed out on `a1` retry during `task-2090`, `run_layer3()` crashed with an uncaught `AgentError`.
- **Expected Contract:** Operational agent failures after retry/fallback must mark the span `BLOCKED` and return a `technical` `Escalation`.
- **Classification:** `TRACK_B_IMPLEMENTATION_DEFECT`.

### Finding 3.3 — Layer 3 Behaviour on Genuine Disagreement
- **Lines:** `src/orchestrator/machine.py:341–374` and `src/orchestrator/pipeline.py:138–170`
- **Actual Behaviour:** `C1` grounded both `A1` (`8`) and `A2` (`6`) outputs, `C3_RETRY_CEILING = 2` was respected (`retries_used = 2`), `1` disagreement `Escalation` was raised, and `TrackBOrchestrator` halted at Layer 3 (`blocked=True`). Stopping at Layer 3 on an unresolved blocking disagreement is **correct** per contract; the defect is *why* C3 disagreed (Finding 3.1).

---

## 4. Measurement Runner Findings (`storage/run_track_b_probes.py`)

1. **Runner Crash History:**
   - Run 1 (`task-2090` attempt 1): Failed at import (`ModuleNotFoundError: No module named 'scripts'`).
   - Run 2 (`task-2090` attempt 2): Crashed at `machine.py:327` due to unhandled `AgentError` on NIM timeout during `run_track_b_e2e("live")`, aborting subsequent probes.
   - Run 3 (`task-2099`): Failed at `record_decision_1(decision="accepted")` (`TypeError`, expected `accepted=True`).
   - Run 4 (`task-2099` fix): Failed at `WHERE id = 1` (`sqlite3.OperationalError: no such column: id`, SQLite uses `rowid`).
   - Run 5 (`task-2114`): Exited `0` and wrote `storage/track_b_run.json`.
2. **Execution Coupling (`MEASUREMENT_RUNNER_DEFECT`):**
   - `P14` (conflict ordering) used live `A1`/`A2` NIM clients instead of deterministic adapters, causing `P14` to halt at Layer 3 (`conflict_blocked_change_intent: false`) instead of testing Layer 5 conflict-before-diff (which is already proven in deterministic unit tests, `test_pipeline_flow_fixes.py`).
   - `P21` (`run_b10_real_a1_eval`) was executed separately (`b10-real-a1-20261207T070301Z`, `CACHE_HIT`) and inserted into `storage/track_b_run.json`.

---

## 5. Integration Findings (`MISSING_TRACK_A_INPUT`)

Inspection of `tests/fixtures/registries/` confirms only two synthetic registries exist:
- `kvb_msme_policy_synthetic.registry.json` (synthetic `DocType.POLICY`)
- `rbi_prepayment_charges_synthetic.registry.json` (synthetic `DocType.CIRCULAR`)

Absent from the repository:
- Real Track A registries generated by `src.docintel.api.process_document()` (`load_policy()` raises `DocIntelError: layer2_unavailable`).
- RBI MSME Amendment registry (`RBI/2025-26/206`), RBI UCB Credit Facilities registry (`RBI/2026-27/40`), and Rasterised MSME Amendment OCR registry.

The Track B `ClauseRegistry` contract supports all of these inputs; the missing document-level baselines (`P12`, `P13`, `P15`) for those circulars are caused by `MISSING_TRACK_A_INPUT`.

---

## 6. Model Configuration Findings (`MODEL_PROVIDER_ISSUE`)

- **`config/models.toml`:** `[a2]` configures `model = "moonshotai/kimi-k3.1-pro"`, `fallback = "nvidia/nemotron-3-ultra-550b-a55b"`. `[a5]` configures `model = "nvidia/nemotron-3-ultra-550b-a55b"`.
- **Actual Resolution:** `moonshotai/kimi-k3.1-pro` failed operationally on NVIDIA NIM, so `LLMClient._call_with_fallback()` routed `a2` to `nvidia/nemotron-3-ultra-550b-a55b` and recorded the resolved model in `Usage.model` and `llm_records`.
- **Impact:** `a1` (`minimaxai/minimax-m3.1-flash`) and `a2` (`nvidia/nemotron-3-ultra-550b-a55b`) remain different model families (`a1_a2_same_family = false`). However, `a2` and `a5` share the same resolved model (`nvidia/nemotron-3-ultra-550b-a55b`), and `TrackBRunResult.model_ids` (`scripts/track_b_e2e.py:165`) reads `configs[slot].model` statically rather than updating from `llm_records`.

---

## 7. Prioritized Root Causes

1. **`TRACK_B_IMPLEMENTATION_DEFECT` — `C3` `subject` similarity (`sim >= 0.45`) vs divergent `A1`/`A2` `subject` conventions:** Causes false `0.0` agreement and halts Layer 3 on every run where A1 outputs object subjects and A2 outputs actor subjects.
2. **`MISSING_TRACK_A_INPUT` — Missing Track A registries for MSME Amendment, UCB Circular, and Rasterised OCR Amendment:** Prevents real end-to-end document-level measurement (`P12`, `P13`, `P15`).
3. **`TRACK_B_IMPLEMENTATION_DEFECT` + `MEASUREMENT_RUNNER_DEFECT` — Uncaught `AgentError` on C3 retry (`machine.py:327`) and coupled `P14` runner:** Allows operational timeouts on C3 retry to crash instead of `BLOCKED`, and prevented `P14` from exercising Layer 5 during the measurement script.
