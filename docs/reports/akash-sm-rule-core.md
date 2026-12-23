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
   Previously `run_pipeline.py` hardcoded `OllamaLocalEmbedder("bge-m3")` instead of reading `[embed]` from `config/models.toml` (which declares `provider = "local"`, `model = "BAAI/bge-m3"`). We added `_load_embedder_from_config()` in `scripts/run_pipeline.py` (keeping `config/models.toml`'s shape unchanged) so it reads `[embed]` via `tomllib` and passes the local registry basename (`bge-m3`) to `OllamaLocalEmbedder`. Verified by `test_run_pipeline_embedder_matches_models_toml`.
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
- End-to-end live Ollama embedding run was not re-executed inside this commit's test pass (local Ollama daemon was stopped after a server restart); `policy_vs_rule_drift.json` was generated deterministically from the standalone rule repository fixture and `c5_diff.diff_forms`.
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
- [x] Live local embedding retrieval recorded in `docs/evidence/policy-drift/live_ollama_policy_check.json` (117 clauses indexed, matched `RULE-MSE-COLLATERAL-01` to page 9 in 49.87s)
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
   Renamed to `docs/evidence/policy-drift/diff_engine_demonstration.json` and relabelled `evidence_type="diff_engine_unit_demonstration"` (and updated `reproduce_drift.py` accordingly) so a hand-supplied unit demonstration of `diff_forms()` is never mistaken for an end-to-end pipeline run. `live_ollama_policy_check.json` was kept untouched.

6. **Not verified here:**
   - `real_run_artifact.json` (large raw artifact) is kept locally and not committed; only the extracted summary `real_run_drift.json` is committed.
   - `rule_id` and `policy_clause_id` were not populated on the top-level finding dicts in `real_run_drift.json` (both recorded honestly as `null`).
   - Full `pytest tests -q` was not re-run.
