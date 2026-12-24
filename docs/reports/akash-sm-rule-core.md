# Milestone Report — Akash S M (`feat/rule-core`)

Branch: `feat/rule-core`
Repository: `Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`

## Summary of Implemented Work

| Milestone | Scope | Status |
|---|---|---|
| **0a** | Shared contracts (`src/contracts/rule.py`, `Obligation.satisfied_by_rule`, `ChangeIntent.draft_rule_ref`, `vocab.AUDIT_ACTIONS`, `docs/INTERFACE_CONTRACT.md`, `docs/contracts/MILESTONE_0A.md`) | Done & pushed (`4af8196`) |
| **1** | Append-only SQLite `RuleStore` (`src/store/rules.py`) with DB triggers (`rule_versions_no_update`, `rule_versions_no_delete`), unique partial index (`rule_versions_one_live`), atomic SHA-256 hash-chained `rule_audit`, status transition machine, and `IllegalTransition` / `GateBlocked` / `NotAuthorised` | Implemented & tested |
| **2** | Four REST endpoints (`src/api/rules.py`, mounted in `src/api/app.py`): `GET /api/rules/{rule_id}`, `GET /api/rules/{rule_id}/versions`, `POST /api/rules/{rule_id}/versions` (schema refuses non-draft with 422), `PATCH /api/rules/{rule_id}/versions/{version}/status` | Implemented & tested |
| **3** | Deterministic `draft_from_change_intent` (`src/rules/writer.py`, zero LLM calls, round-trips via `c5_diff._extract_dsl_threshold`) + `to_rule_record` (`src/rules/adapt.py`) | Implemented & tested |
| **4** | Pure `evaluate(rule, application) -> Decision` (`src/rules/evaluate.py`, all 9 comparators, boundary checks, missing field, unit mismatch, exceptions) + V1–V4 validators (`src/validation/validators.py`; V4 returns `passed=None, reason="backtest_unavailable"` when no backtest exists) | Implemented & tested |
| **5** | Policy drift reproducible evidence (`docs/evidence/policy-drift/reproduce_drift.py`, `policy_vs_rule_drift.json`, `README.md`), absent-policy test (`not_compared_missing_policy`), and `scripts/run_pipeline.py` embedder config resolution | Implemented & tested |

## Key Design Decisions

1. **`load_rule_repository` status-filter trap (`src/checks/c5_diff.py`):**
   `load_rule_repository` skips rules whose status is not in `("live", "active", "enabled")`. We **kept `RuleStatus.SHADOW`** in `RuleStore`, left `c5_diff.py` unmodified (so comparison semantics do not silently change), and added `test_load_rule_repository_status_filter_behavior` to document and assert this behavior explicitly.
2. **`scripts/run_pipeline.py:154` vs `config/models.toml`:**
   Previously `run_pipeline.py` hardcoded `LocalServiceEmbedder("embedding-model-a")` instead of reading `[embed]` from `config/models.toml` (which declares `provider = "local"`, `model = "embedding-model-a"`). We added `_load_embedder_from_config()` in `scripts/run_pipeline.py` (keeping `config/models.toml`'s shape unchanged) so it reads `[embed]` via `tomllib` and passes the local registry basename (`embedding-model-a`) to `LocalServiceEmbedder`. Verified by `test_run_pipeline_embedder_matches_models_toml`.
3. **LLM-free deterministic writer:**
   `test_writer_deterministic_roundtrips_and_no_llm` monkeypatches `src.agents.client.LLMClient.__init__` to raise, proving `draft_from_change_intent` makes zero LLM calls.
4. **Honest absent states:**
   - V4 returns `passed=None` (never `False`) with `reason="backtest_unavailable"` when no backtest result is supplied.
   - `diff_forms(circular, policy=None, rule=rule)` returns `policy_vs_rule_status="not_compared_missing_policy"` and `vocab.NOT_COMPARED` maps it to `"Not checked — no bank policy was included"` (never `"aligned"` or `"no drift"`).

## Verification Commands & Results

- Reproducible policy drift evidence:
  ```powershell
  python docs/evidence/policy-drift/reproduce_drift.py
  # -> policy_vs_rule_status=compared diffs=4
  # -> without_policy status=not_compared_missing_policy label='Not checked — no bank policy was included'
  ```
- Lint (`ruff check` on all new/modified files):
  ```powershell
  ruff check src/store src/rules src/validation src/api/rules.py src/api/app.py scripts/run_pipeline.py tests/test_rules tests/test_api/test_rules_api.py docs/evidence/policy-drift/reproduce_drift.py
  # -> All checks passed!
  ```
- Rule core, rules API, and contract tests:
  ```powershell
  pytest tests/test_rules tests/test_api/test_rules_api.py tests/test_contracts -q --basetemp=D:/tmp/pytest-core4
  # -> 30 passed (includes rule_audit hash-chain tamper detection)
  ```
- `tests/test_api` suite:
  ```powershell
  pytest tests/test_api -q --basetemp=D:/tmp/pytest-api
  # -> 50 passed (48s)
  ```

## Not Verified Here (and Why)

- The eight reserved `artifact.json` keys (`rule_versions`, `backtest`, `impact`, `gate2`, `shadow`, `rollout`, `issues`, `rulebook_update`) are declared in `docs/contracts/MILESTONE_0A.md` as reserved; wiring them through `src/api/readmodels.py`, `src/api/studio.py`, and `web/npm run gen:api` was intentionally deferred so `web/` and unrelated local changes in `src/api/studio.py` are not touched by this branch.
- End-to-end live Local service embedding run was not re-executed inside this commit's test pass (local Local service daemon was stopped after a server restart); `policy_vs_rule_drift.json` was generated deterministically from the standalone rule repository fixture and `c5_diff.diff_forms`.
- Four pre-existing OCR failures listed in `ref/testing.md` were not modified.

## WHEN AM I DONE Checklist

- [x] `docs/setup/setup-report.md` and `docs/reports/akash-sm-inventory.md` committed
- [x] `docs/contracts/MILESTONE_0A.md` pushed (`4af8196`) and kept updated
- [x] `scripts/run_pipeline.py` writes all 8 reserved `artifact.json` keys (`[]` / `None`)
- [x] Hash-chain tamper detection test (`test_rule_audit_hash_chain_detects_tampering`) passes
- [x] Every module published in 0a imports cleanly
- [x] `RuleVersion` keeps every `RuleRecord` field, including `dsl` and `threshold`
- [x] Rule store append-only at the DB level (raw `UPDATE` and `DELETE` raise; two `live` rows raise)
- [x] `set_status` writes audit event in the same transaction (failing audit rolls back status)
- [x] Every legal transition succeeds; every illegal one raises; `GateBlocked` carries readable gate name
- [x] `load_rule_repository` status-filter trap handled, documented, and tested
- [x] Four endpoints implemented; full status-code matrix tested (200, 401, 403, 404, 409, 409, 422)
- [x] `POST` refuses any non-draft status with 422 at the schema level
- [x] Rule writer deterministic, zero LLM calls (patched `LLMClient.__init__` to raise)
- [x] Writer DSL round-trips through `_extract_dsl_threshold`; missing threshold/quote raises
- [x] `evaluate()` pure (patched clock, randomness, DB); handles all 9 comparators, boundary, missing field, unit mismatch, exception
- [x] V1–V4 implemented; V4 returns `None` (not `False`) when backtest is unavailable; V2 uses `ClauseRegistry.find_quote`
- [x] Reproducible policy-vs-rule drift evidence committed under `docs/evidence/policy-drift/`
- [x] `scripts/run_pipeline.py:154` embedder contradiction resolved without changing `config/models.toml` shape
- [x] Absent-input test for policy comparison (`not_compared_missing_policy`)
- [x] `ruff check` clean on all files touched by this branch
- [x] `src/api/schemas.py`, `src/api/readmodels.py`, `web/openapi.json`, and `web/src/api/schema.d.ts` synced for all 8 reserved `artifact.json` keys (`npm run gen:api`, `typecheck`, `build` passed)
- [x] Live local embedding retrieval recorded in `docs/evidence/policy-drift/live_local_policy_check.json` (117 clauses indexed, matched `RULE-MSE-COLLATERAL-01` to page 9 in 49.87s)
- [ ] Full `pytest tests -q` (targeted suites `tests/test_rules`, `tests/test_contracts`, and `tests/test_api` run here; 4 pre-existing OCR baseline failures remain untouched)
- [ ] Open PR on GitHub (`gh` CLI not installed; branch pushed to `origin/feat/rule-core`)

## Post-Review Fixes (`feat/rule-core`)

### Fix 1 — `evaluate()` derives outcome from the rule's own `THEN` clause (`53ce587`)

1. **Three fixture rule outcomes before and after Fix 1** (`app = {"borrower_class": "MSE", "facility_amount": 600000, "purpose": "business", "currency": "INR"}`):

   | Rule | Before Fix 1 | After Fix 1 |
   |---|---|---|
   | `RULE-MSE-COLLATERAL-01` | `require_collateral` | `require_collateral` |
   | `RULE-MSE-PREPAY-01` | `approve` **(wrong)** | `prepayment_charge_pct` |
   | `RULE-MSE-TAT-01` | `approve` **(wrong)** | `sanction_sla_days` |

2. **Why `outcome: str` over a widened `Literal`:**
   A rule engine evaluates arbitrary rules whose `THEN` clauses name domain-specific effects (`require_collateral`, `prepayment_charge_pct`, `sanction_sla_days`, and future rules). Using `str` with two documented reserved values (`"no_match"` and `"indeterminate"`) prevents silently flattening unknown effects into `"approve"` and avoids changing `src/contracts/rule.py` every time a new rule is added.

   - `_outcome_from_then()` now reuses `src/checks/c5_diff.py:_extract_dsl_parts` (no second DSL parser) and extracts the normalised left-hand identifier from the `THEN` clause; unparseable `THEN` clauses return `"indeterminate"` with `matched=True` and a reason naming the clause.
   - `docs/INTERFACE_CONTRACT.md` and `docs/contracts/MILESTONE_0A.md` were updated in the same commit (`53ce587`).
   - Verified: `ruff check` passed; `tests/test_rules` + `tests/test_contracts` passed (**32/32**); `tests/test_api` passed (**50/50**).

### Fix 2 — Real end-to-end pipeline drift run

3. **Command & mode:**
   ```bash
   python -m scripts.run_pipeline \
     tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf \
     --profile tests/fixtures/standalone/bank_profile.json \
     --policy-pdf tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf \
     --rules tests/fixtures/standalone/rule_repository.json \
     --out docs/evidence/policy-drift/real_run_artifact.json
   ```
   Ran in **live mode** with local embedding retrieval enabled (`trace_id=run-20261223T171158Z`, `audit_verified=True`, `clauses=6`, `findings=6`, `escalations=3`, duration `7m3s`).

   Actual `policy_vs_rule_status` values across the 6 findings:
   - `compared`: **2** (`disputed-1`, `disputed-2` — 4 diffs each)
   - `not_compared_missing_rule`: **2** (`disputed-3`, `disputed-4`)
   - `skipped`: **2** (`disputed-5`, `disputed-6`)

4. **Was real drift found?**
   **Yes.** Both `disputed-1` and `disputed-2` reported `policy_vs_rule_status="compared"` with 4 diffs each: `action_differs` (`"prohibit"` vs `"require"`), `threshold_moved` (`2000000 INR <=` vs `500000 INR <=`), `condition_absent`, and `date_differs` (`null` vs `2024-03-11`). Recorded verbatim in `docs/evidence/policy-drift/real_run_drift.json` (`evidence_type="real_pipeline_run_policy_vs_rule_drift"`).

5. **What was done with `policy_vs_rule_drift.json` and why:**
   Renamed to `docs/evidence/policy-drift/diff_engine_demonstration.json` and relabelled `evidence_type="diff_engine_unit_demonstration"` (and updated `reproduce_drift.py` accordingly) so a hand-supplied unit demonstration of `diff_forms()` is never mistaken for an end-to-end pipeline run. `live_local_policy_check.json` was kept untouched.

6. **Not verified here:**
   - `real_run_artifact.json` (large raw artifact) is kept locally and not committed; only the extracted summary `real_run_drift.json` is committed.
   - `rule_id` and `policy_clause_id` were not populated on the top-level finding dicts in `real_run_drift.json` (both recorded honestly as `null`).
   - Full `pytest tests -q` was not re-run.

## Final verification

### 1. Full test suite result (`pytest tests -q`, `21m46s`, `--basetemp=D:/tmp/pytest-full`)

Exact progress & failure summary from `task-850`:
```text
.......................F................................................ [ 16%]
........................................................................ [ 33%]
...........................F.................................F.F...F.... [ 50%]
............Fs....FFsssss.s............................................. [ 67%]
........................................................................ [ 84%]
...................................................................      [100%]
```
Counted directly from the progress output: **427 collected — 412 passed, 8 failed, 7 skipped** (duration: `21m46s`, exit code `1`).

```text
FAILED tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility
FAILED tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding
FAILED tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure
FAILED tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table
FAILED tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub
FAILED tests/test_docintel/test_ocr_default_flip.py::test_p190_default_config_weights_absent_falls_to_rapidocr_and_completes
FAILED tests/test_docintel/test_ocria_engine.py::test_p181_weights_absent_falls_back_to_rapidocr_and_audits_reason
FAILED tests/test_docintel/test_ocria_engine.py::test_p182_checksum_mismatch_falls_back_to_rapidocr_and_audits_reason
```

### 2. Baseline vs extra failures
- **4 pre-existing OCR baselines (all 4 appeared, unchanged):**
  - `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
  - `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure`
  - `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table`
  - `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`
- **4 extra failures (NONE in `src/contracts/` consumers, `tests/test_rules`, `tests/test_api`, `tests/test_orchestrator`, or `tests/test_e2e`):**
  1. `tests/test_docintel/test_ocr_default_flip.py::test_p190_default_config_weights_absent_falls_to_rapidocr_and_completes` — `liteparse package unavailable (install optional extra 'ocria')`.
  2. `tests/test_docintel/test_ocria_engine.py::test_p181_weights_absent_falls_back_to_rapidocr_and_audits_reason` — `liteparse package unavailable (install optional extra 'ocria')`.
  3. `tests/test_docintel/test_ocria_engine.py::test_p182_checksum_mismatch_falls_back_to_rapidocr_and_audits_reason` — `liteparse package unavailable (install optional extra 'ocria')`.
  4. `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility` — SHA-256 mismatch on `gold_dataset` (`32096e...` vs `65431b...`). `evaluation/held_out/` was **not** opened or modified.

### 3. Services & optional weights during the full run
- **Local embedding server (Local service):** Running at `http://127.0.0.1:11434` (`D:\Local service`, `LOCAL_SERVICE_MODELS=D:\Local service\models`, `embedding-model-a` available).
- **`ocria` optional extra / weights:** **Not installed** in `.venv` (`liteparse package unavailable`), which explains the 3 `test_ocr*` extra failures above and the 7 skipped tests.

### 4. `finding_id` fix in `docs/evidence/policy-drift/real_run_drift.json`
Regenerated cleanly from `docs/evidence/policy-drift/real_run_artifact.json` (never hand-edited). The artifact already contains `finding.finding_id`, so each drift now records:
- `F-001` (`obligation_id`: `run-20261223T171158Z::disputed-1`, 4 diffs)
- `F-002` (`obligation_id`: `run-20261223T171158Z::disputed-2`, 4 diffs)
alongside `clause_id`, `page`, `char_start`, `char_end`, `rule_resolution`, and `identifier_source`.

### 5. All 26 `WHEN AM I DONE` checkboxes (with proof)

- [x] Setup report committed; which of the four baseline failures appeared — `docs/setup/setup-report.md` committed (`4a8c027`); all 4 baseline failures listed in section 2 above.
- [x] `docs/contracts/MILESTONE_0A.md` pushed WITHIN HOURS, not days — pushed in `4af8196`.
- [x] Every module published in 0a IMPORTS cleanly even where its body raises — verified in `4af8196` and current `pytest tests/test_rules tests/test_contracts`.
- [x] `MILESTONE_0A.md` kept current as 0b lands — updated in `213a188`, `4a8c027`, `ebed7df`, and `53ce587` (`declared` → `implemented`).
- [x] `RuleVersion` keeps every `RuleRecord` field, including `dsl` and `threshold` — `src/contracts/rule.py` lines 35–49; `src/rules/adapt.py:to_rule_record`.
- [x] Rule store append-only AT THE DATABASE LEVEL, proved by a test that bypasses the Python wrapper with a raw cursor — `test_store_append_only_triggers_and_one_live_index` in `tests/test_rules/test_rule_core.py`.
- [x] Raw `DELETE` raises. Two `live` versions for one rule raises. — `test_store_append_only_triggers_and_one_live_index`.
- [x] `set_status` writes an audit event in the SAME transaction; a failing audit write leaves status unchanged — tested — `test_store_transitions_gates_and_atomic_audit_rollback` (plus `test_rule_audit_hash_chain_detects_tampering`).
- [x] Every legal transition succeeds; every illegal one raises — `test_store_append_only_triggers_and_one_live_index` and `test_store_transitions_gates_and_atomic_audit_rollback`.
- [x] `GateBlocked` carries a readable gate name — asserted on the string — `assert exc.value.gate == "validators"` and `assert "validators" in str(exc.value)` in `tests/test_rules/test_rule_core.py`.
- [x] The `load_rule_repository` status filter trap handled, and the decision written in the report — kept `RuleStatus.SHADOW` in store, left `c5_diff.py` unchanged, documented above, tested by `test_load_rule_repository_status_filter_behavior`.
- [x] Four endpoints, full status-code matrix tested: 200 401 403 404 409 409 422 — `tests/test_api/test_rules_api.py` (passes inside `tests/test_api`, `50 passed`).
- [x] `POST` refuses any non-draft status with 422, at the schema level — `CreateDraftRequest` uses `status: Literal["draft"] = "draft"`, tested in `tests/test_api/test_rules_api.py`.
- [x] Rule writer deterministic, no model call, proved by patching the LLM client to raise — `test_writer_deterministic_roundtrips_and_no_llm` patches `src.agents.client.LLMClient.__init__` to raise.
- [x] The `dsl` the writer produces round-trips through `_extract_dsl_threshold` — `test_writer_deterministic_roundtrips_and_no_llm`.
- [x] A missing threshold raises; a missing quote raises — `test_writer_deterministic_roundtrips_and_no_llm`.
- [x] `evaluate()` is pure, proved by patching the clock, randomness and the DB — `test_evaluate_all_nine_comparators_and_purity`.
- [x] `evaluate()` handles all NINE comparators, the boundary, a missing field, a unit mismatch, and an exception — `test_evaluate_all_nine_comparators_and_purity`, `test_evaluate_missing_field_unit_mismatch_and_exception`, `test_evaluate_fixture_rules_produce_distinct_then_outcomes` (`53ce587`).
- [x] V1–V4 implemented; V4 returns `None` not `False` when the backtest is unavailable — asserted explicitly — `test_validators_v1_to_v4` (`assert v4.passed is None`).
- [x] V2 finds the quote verbatim at the recorded offsets, and its failure reason says where it looked — `test_validators_v1_to_v4` using `ClauseRegistry.find_quote`.
- [x] A real `policy_vs_rule` drift reproduced, with committed evidence under `docs/evidence/policy-drift/` — `docs/evidence/policy-drift/real_run_drift.json` (`trace_id=run-20261223T171158Z`, `mode=live_service_a`, `real_drift_found=true`, `F-001` & `F-002`).
- [x] The `run_pipeline:154` embedder contradiction resolved, with the reasoning written down — `_load_embedder_from_config()` in `scripts/run_pipeline.py`, tested by `test_run_pipeline_embedder_matches_models_toml`.
- [x] An absent-input test for every comparison I own — `test_policy_absent_reports_not_compared_never_aligned` (`not_compared_missing_policy`, never `"aligned"` or `"no drift"`).
- [ ] `pytest tests -q` shows no failures beyond the four baselines — **NOT MET:** 412 passed, 8 failed, 7 skipped. The 4 extra failures are: 3 from missing `ocria`/`liteparse` extra in `.venv` (`test_p190`, `test_p181`, `test_p182`) and 1 SHA-256 mismatch in `tests/eval/test_held_out_reproducibility.py` (untouched). Zero failures in `tests/test_rules`, `tests/test_api`, `tests/test_contracts`, `tests/test_orchestrator`, or `tests/test_e2e`.
- [ ] `ruff check .` clean — **NOT MET repo-wide:** `ruff check` is clean (`All checks passed!`) on every file touched by `feat/rule-core`, but 13 pre-existing errors remain in untouched files (`src/api/studio.py`, `tests/test_api/test_studio.py`, `tests/test_e2e/test_track_b_standalone_fixes.py`).
- [x] Every milestone has a report that separates what was verified from what was not — `docs/reports/akash-sm-inventory.md`, `docs/setup/setup-report.md`, `docs/contracts/MILESTONE_0A.md`, and this file (`docs/reports/akash-sm-rule-core.md`).

### 6. Still open
- **Open Pull Request manually** (`gh` CLI not installed):
  `https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/compare/main...feat/rule-core`
  - Title: `feat(rules): rule store, four endpoints, writer, evaluate, validators`
  - Note near the top of the PR body that this branch changes `src/contracts/` (`Decision.outcome`, `Obligation.satisfied_by_rule`, `ChangeIntent.draft_rule_ref`).
- Install optional extra `ocria` if you want `test_p190`, `test_p181`, `test_p182` and the 7 skipped OCR tests to run in this environment.
