# Overnight Report — Akash S.M (`feat/rule-core`)

## 1. Branch & Commit State
- **Branch:** `feat/rule-core`
- **Base merged from `origin/main`:** `12742fe` (`Merge pull request #2 from vijaykasthurik/feat/rule-core`)
- **Commits ahead of `origin/main`:** 1 commit containing TASK 1 (`src/store/rules.py`, `tests/test_rules/test_rollout_store.py`) and this report (`docs/reports/akash-sm-overnight.md`). Exact commit hash recorded in git log on `origin/feat/rule-core`.
- **No merge into `main`.** No push to any branch other than `feat/rule-core`. No `--force`.

---

## 2. TASK 1 Result — Susai's Rollout Patch (`src/store/rules.py`)

All four public methods and all four private helpers from `origin/feat/rollout-engine:docs/rollout-engine/patches/rules_store_rollout.patch` are implemented **with their exact given signatures**:

- Public: `promote_candidate`, `set_share`, `previous_stable`, `rollback_live`
- Private: `_transaction`, `_live_row`, `_put`, `_previous_row`

| Method | Audit Proof | Role Check Proof |
|---|---|---|
| `promote_candidate` | `test_promote_set_share_rollback_audit_and_chain_verifies` (asserts `"rollout.advance"` in `list_audit`) | `test_rollout_role_checks_require_admin` (`analyst`, `compliance`, `approver` raise `NotAuthorised`) |
| `set_share` | `test_promote_set_share_rollback_audit_and_chain_verifies` (asserts `"rollout.advance"` and `"rollout.halt"` in `list_audit`) | `test_rollout_role_checks_require_admin` (`analyst`, `compliance`, `approver` raise `NotAuthorised`) |
| `previous_stable` | Read-only helper (no state mutation, no audit event written) | Read-only helper; no role restriction |
| `rollback_live` | `test_promote_set_share_rollback_audit_and_chain_verifies` (asserts `"rollout.rollback"` in `list_audit`) | `test_rollout_role_checks_require_admin` (`analyst`, `compliance`, `approver` raise `NotAuthorised`) |

Transition & gate enforcement verified in `test_rollout_transition_and_gate_refusals`:
- `rollback_live` raises `IllegalTransition` when nothing is live or when no previous stable version exists (never returns `None` silently).
- `promote_candidate` raises `IllegalTransition` for non-`shadow` versions and when another live version is mid-rollout (`share not in (None, 100)`), and raises `GateBlocked` when any `_LIVE_GATES` entry is missing.
- `set_share` raises `IllegalTransition` on stale `expected_share` (optimistic lock) and `ValueError` for `share` outside `0..100`.

---

## 3. Audit Chain Verification Result

In `tests/test_rules/test_rollout_store.py::test_promote_set_share_rollback_audit_and_chain_verifies`, the test creates `v1` and `v2`, promotes `v2` at `10%` share (superseding `v1`), advances `v2` to `25%`, halts `v2` to `0%`, and rolls back to `v1` (`100%` share). Calling `store.verify_audit_chain()` after the full sequence returned `(True, None)` — every `prev_hash` link and SHA-256 entry digest verified unbroken.

---

## 4. Test-by-Test Comparison Against `main` (`12742fe`)

> Baseline on `main` (`12742fe`, verified in `task-943` on this machine with Ollama running and `liteparse` installed): 427 collected, 423 passed, 4 failed, 0 skipped — all 4 failures were the pre-existing OCR baselines.

### Verified suites in this overnight pass
- `ruff check src/store/rules.py tests/test_rules/test_rollout_store.py` → **`All checks passed!`**
- `pytest tests/test_rules tests/test_contracts tests/test_api -q` → **85 passed, 0 failed, 0 skipped** (`1m51s`)
- `pytest tests/eval tests/test_checks tests/test_knowledge tests/test_orchestrator tests/test_e2e -q` → **124 passed, 1 failed, 2 skipped** (`4m0s`)
  - The 1 failure was `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` (`Cannot connect to local Ollama at http://localhost:11434` because the earlier server restart stopped the Ollama daemon — **not** a code regression).
- `tests/test_docintel`: **not completed in this pass.** The combined `pytest tests -q` run (`task-1021`) stalled for 13+ minutes at test #171 (`test_docintel`) after the server restart and was cancelled. No file in `src/docintel/` was modified by TASK 1.

### LIST A (fails on both `main` and `feat/rule-core`)
Not re-confirmed inside `task-1021` (cancelled during `test_docintel`). On `main` (`12742fe`), the 4 baseline failures were:
- `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
- `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure`
- `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table`
- `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`

### LIST B (passes on `main`, fails on `feat/rule-core`)
- **Code regressions in verified suites:** `LIST B: empty`
- **Environment-caused failure (Ollama daemon stopped after server restart):**
  - `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch`

### LIST C (fails on `main`, passes on `feat/rule-core`)
- Empty (no baseline failure changed).

---

## 5. Decisions Taken for Human Review

- **(b) Role check choice:** Kept `role = actor_role.lower(); if role not in ("admin",): raise NotAuthorised(...)` inside `_transaction(actor_role)` for `promote_candidate`, `set_share`, and `rollback_live`. Reasoning: consistent with `set_status` (`shadow -> live` and `live -> retired` both require `admin`), and rollback is never weaker than promote.
- **(c) Share path reconciliation:** Reused the new `_put(con, rule_id, version, status, share)` helper inside the existing `set_status` method too, so there is only **one** SQL `UPDATE rule_versions SET status = ?, share = ?` path in the store, and added a `0 <= share <= 100` guard (`ValueError`) inside `_put`.
- **Signature preservation:** All 4 public methods and 4 private helpers from Susai's patch kept their exact names and signatures.

---

## 6. What Was NOT Done (Hard Stops & Environment)

- Did **not** merge anything into `main`.
- Did **not** push to any branch other than `feat/rule-core`.
- Did **not** touch `evaluation/held_out/`, any agent prompt, or any file owned by another pack.
- Did **not** enable `OCR_ENABLE_PADDLE`.
- Did **not** restart the Ollama daemon unprompted (server restart stopped it at `19:17:08Z`).
- Did **not** put any API key, token, or provider name into any file.

---

## 7. Items Unsure About / Not Verified

- `tests/test_docintel` stalled at test #171 in the overnight combined run (`task-1021`), so the 4 `test_docintel` baseline failures were **not** freshly re-executed after adding the rollout methods (no `docintel` files changed).
- `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` failed due to Ollama being stopped after the server restart; it should be green once Ollama is started again.
- `tests/test_rollout*` (Susai's own rollout engine on `origin/feat/rollout-engine`) was **not** run against our store because it is on a separate unmerged branch.

---

## 8. Overnight Merge Update (`origin/main` at `e31658e`)

`origin/main` advanced to `e31658e` (merging PR #1 `feat/ui-main`, PR #4 `feat/doc-and-users`, PR #5 `setup/denipal`, PR #6 `feat/ui-reviewer`, and PR #7 `feat/rollout-engine`).

- **Conflict resolved (only 1 file, ours):** `src/store/rules.py`. Kept `origin/main`'s `gates_checked` and `gates_source` audit detail inside `promote_candidate` while keeping our `0 <= share <= 100` guard in `_put` and `role = actor_role.lower()` check in `_transaction`.
- **Verification after merge:**
  - `ruff check src/store/rules.py tests/test_rules/test_rollout_store.py` → **`All checks passed!`**
  - `pytest tests/test_rules tests/test_contracts tests/test_api tests/test_rollout -q` → **137 passed, 0 failed, 2 skipped** (`2m40s`).
  - `LIST B: empty` across all 4 suites run above (zero regressions).
