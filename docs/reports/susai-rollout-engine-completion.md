# Rollout engine, milestones B1 to B7: completion report

Owner: Sudharsan E (work pack `VINCARA_02_Sudharsan`). Written 24 December 2026.

| | |
|---|---|
| Regressions caused by this branch (List B) | **none** |
| Work order checklist | **21 MET, 7 NOT MET, 28 in total** |
| Rollout and rollback | **Not available on this branch.** Proven against a stand-in only. Blocked on four functions in `src/store/rules.py`. |

Commands are for Git Bash, from the repository root, with the project installed with all four extras.

**Added later.** This report describes `24db09b` and its results are left as they were. Since then:

- Items 1 and 28 are met. The setup report, the test report and one report per milestone were written.
- Items 20, 21, 22 and 25 are met. The four functions landed in the rule store in `70d73f5`, the stand-in store was
  deleted, and every rollout and rollback test now runs on the real one. See [B6](sudharsan-b6-rollout.md).
- Item 27 is reported in [susai-overnight.md](susai-overnight.md).
- The proposed patch and its folder were removed, because the change is on `main`.

## Section 1: Identity

Everything below describes commit `24db09b`. The only later commit is the one that adds this report.

```
$ git branch --show-current
feat/rollout-engine

$ git log -1 --format='%h %ad %an %s'
24db09b Thu Dec 24 00:07:39 2026 +0530 redeyeshu007 chore(integrate): merge feat/rule-core docs and evaluation checksum fix

$ git rev-list --count origin/main..HEAD
6

$ git log --oneline origin/main..HEAD
24db09b chore(integrate): merge feat/rule-core docs and evaluation checksum fix
90f375d docs(rollout-engine): interfaces, handover and rule store patch
f6875ce feat(rollout): issue list adapter that fails closed; store capability check
5e8d305 docs(reports): rollout engine report and inventory
9a3190b docs(contracts): request rollout operations; regenerate API types
0716c42 feat(rollout): history, backtest, impact, Gate 2, shadow, rollout and mock bank

$ git log -1 --format='%h %ad %an %s' origin/main
12742fe Thu Dec 24 00:34:42 2026 +0530 AKASH S.M Merge pull request #2 from vijaykasthurik/feat/rule-core

$ git diff --name-only origin/main...HEAD
data/history/MANIFEST.md
data/history/decisions_12m.jsonl.gz
docker/api.Dockerfile
docs/contracts/REQUESTS.md
docs/reports/sudharsan-inventory.md
docs/reports/sudharsan-rollout-engine.md
docs/rollout-engine/HANDOVER.md
docs/rollout-engine/contracts.md
docs/rollout-engine/patches/README.md
docs/rollout-engine/patches/rules_store_rollout.patch
pyproject.toml
scripts/gen_history.py
src/api/app.py
src/api/auth.py
src/api/lifecycle.py
src/api/schemas.py
src/backtest/__init__.py
src/backtest/effects.py
src/backtest/harness.py
src/backtest/models.py
src/backtest/service.py
src/gate2/__init__.py
src/gate2/signatures.py
src/impact/__init__.py
src/impact/analysis.py
src/mockbank/__init__.py
src/mockbank/app.py
src/mockbank/history.py
src/mockbank/seed.py
src/rollout/__init__.py
src/rollout/cohorts.py
src/rollout/issues_adapter.py
src/rollout/ledger.py
src/rollout/lifecycle_store.py
src/rollout/monitors.py
src/rollout/service.py
src/shadow/__init__.py
src/shadow/service.py
tests/lifecycle_helpers.py
tests/standin_rollout_store.py
tests/test_api/test_lifecycle_api.py
tests/test_backtest/__init__.py
tests/test_backtest/test_harness.py
tests/test_gate2/__init__.py
tests/test_gate2/test_signatures.py
tests/test_impact/__init__.py
tests/test_impact/test_analysis.py
tests/test_mockbank/__init__.py
tests/test_mockbank/test_app.py
tests/test_mockbank/test_history.py
tests/test_rollout/__init__.py
tests/test_rollout/test_issues_adapter.py
tests/test_rollout/test_rollout.py
tests/test_shadow/__init__.py
tests/test_shadow/test_shadow.py
web/openapi.json
web/src/api/schema.d.ts
```

Seven of these files already existed and were changed; the rest are new. The seven:
`docker/api.Dockerfile`, `pyproject.toml`, `src/api/app.py`, `src/api/auth.py`, `src/api/schemas.py`,
`web/openapi.json` and `web/src/api/schema.d.ts`.

**Scope.** Files changed by this branch in folders that belong to others:

| `src/contracts` | `evaluation` | `src/store` | `src/rules` | `src/validation` | `src/knowledge` | `src/rulebook` | `src/users` | `src/issues` | `web` |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | **2** |

The two `web` files are the API types, produced by the project's own generator (`npm run gen:api`).

Two facts a reviewer should know:

- The work order says to create the branch from `main`. It was created from `feat/rule-core`, because the
  shared `evaluate()` and the rule store were not on `main` yet. They are now.
- Files under `evaluation/held_out/` were deleted and written out again from git on the working copy, to
  correct their line endings. Their hashes match the commit. Their contents were not opened.

## Section 2: The test comparison, test by test

**`main` moved during the runs.** Both suites started at 00:18:30 against `main` at `0dbdab1`.
`feat/rule-core` was merged at 00:34:42, making `main` `12742fe`. A regression must fail on this branch,
so every test that fails here was then run on `12742fe` as well. The lists hold for both versions of
`main` unless stated. The full suite was **not** run on `12742fe`.

Command, the same on both sides, started at the same moment, `main` in a separate clean clone:

```
python -m pytest tests -q -rfEs --tb=short -p no:cacheprovider --basetemp=<dir> --junitxml=<file>
```

The project already sets `-q`, so a second `-q` hides the usual "passed, failed" line. The raw summary is
therefore the one in each result file:

```
main   (0dbdab1)  <testsuite name="pytest" errors="0" failures="6" skipped="9"  tests="403" time="3460.912" timestamp="2026-12-24T00:18:31.560312+05:30" >
branch (24db09b)  <testsuite name="pytest" errors="0" failures="5" skipped="13" tests="519" time="3501.705" timestamp="2026-12-24T00:18:31.557312+05:30" >
```

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `0dbdab1` | 403 | 388 | 6 | 9 |
| this branch | 519 | 501 | 5 | 13 |

No test that exists on `main` at `0dbdab1` is missing from this branch.

### LIST A: fails on main AND fails on this branch (pre-existing)

All five fail on `0dbdab1`, on `12742fe` and on this branch.

1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
2. `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure`
3. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table`
4. `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub`
5. `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch`

Tests 1 to 4 are the four baseline failures named in the work pack. Test 5 raises an error because the
local embedding service was not running.

### LIST B: passes on main BUT fails on this branch (regressions)

**LIST B: empty**

### LIST C: fails on main BUT passes on this branch

1. `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility`

**This branch's own work did not fix it.** Akash S M did, in `850d111` and `eb52667`, which were merged
into this branch. It fails on `0dbdab1` and passes on `12742fe`, so against today's `main` it is no
longer a difference. Whether List C has other entries against `12742fe` is not verified.

### LIST D: single-sided failures that were TIMEOUT only, and passed when re-run alone

**LIST D: empty**

### UNRESOLVED

**UNRESOLVED: empty**

### The one single-sided failure, re-run alone

| | First run, `main` | Alone, `main` | Alone, this branch |
|---|---|---|---|
| Result | failed | failed | passed |
| Kind | ASSERT (checksum) | ASSERT (same checksum) | none |
| Free memory | not recorded: it failed before logging began | 4,218 MB | 4,104 MB |

Evidence used: the assertion itself. The test compares file checksums and processes no document, so a page
timeout cannot apply and there is no failed-page record to look for. It failed again with plenty of memory
free, so memory was not the cause. The text `watchdog timeout after` appears in neither suite's saved output.

Two tests that failed on this branch in earlier, overlapping runs passed on both sides here:
`test_dynamic_mode_model_ids...` and `test_stage5_real_track_a_non_groundable_fragment_fails_c1`. No cause
was recorded for the second one at the time.

### Conditions on the machine

| | |
|---|---|
| Local embedding service running | no |
| Optional document-reading model files present | no. Seven tests skip on both sides |
| All four extras installed | yes. `ocria` was missing and was added before these runs |
| Docker installed | no |

Of the 13 skips on this branch, 9 also skip on `main`. The other 4 are new here: one waits for the rule
store functions and three wait for the issue list. A skipped test proves nothing.

## Section 3: Work order, item by item

The 28 items of "WHEN AM I DONE", in order and in the original words. `T/` stands for `tests/`.

| # | Item | Result | Proof, or why not |
|---|---|---|---|
| 1 | Setup report committed | **NOT MET** | No setup report by this owner exists. The files in `docs/setup/` are other people's. |
| 2 | History regenerates BYTE-IDENTICAL from a committed seed | MET | `scripts/gen_history.py --check` printed `identical`; `T/test_mockbank/test_history.py::test_committed_history_is_what_the_generator_produces` |
| 3 | Every decision in the history produced by Akash's REAL evaluate(), not my stand-in — and the report says so explicitly | MET | It was: the generator calls `evaluate()` from `src/rules/evaluate.py`, and no stand-in was used. `src/mockbank/history.py`; `T/test_backtest/test_harness.py::test_self_test_reproduces_the_committed_history`; `data/history/MANIFEST.md`, "Decided by" |
| 4 | MANIFEST.md records the seed, row count, date span, the version change, and THE NEAR-THRESHOLD SHARE | MET | `data/history/MANIFEST.md`; the same test as item 2 compares it with the generator |
| 5 | Rows carry every field any rule in rule_repository.json reads, not just the amount | MET | `T/test_mockbank/test_history.py::test_rows_carry_every_field_any_rule_reads` |
| 6 | At least 2,000 distinct customers; at least one rule version change inside the twelve months | MET | `T/test_mockbank/test_history.py::test_committed_history_has_the_required_shape` and `::test_a_rule_changes_version_inside_the_window` |
| 7 | Self-test passes on the live rule | MET | `T/test_backtest/test_harness.py::test_self_test_reproduces_the_committed_history`, 3 rules, 0 disagreements |
| 8 | Self-test FAILS and names the first disagreement when one history row is corrupted — tested | MET | `T/test_backtest/test_harness.py::test_one_corrupted_row_fails_and_is_named` |
| 9 | run_backtest RAISES when the self-test fails — the raise is asserted | MET | `T/test_backtest/test_harness.py::test_backtest_raises_when_the_self_test_fails` |
| 10 | Backtest reports count, percentage, DIRECTION, and a readable sample | MET | `T/test_backtest/test_harness.py::test_raising_a_threshold_moves_exactly_the_rows_between_one_way` and `::test_the_sample_shows_a_rare_movement_the_wrong_way` |
| 11 | A draft identical to the live rule produces changed == 0 | MET | `T/test_backtest/test_harness.py::test_an_identical_draft_changes_nothing_even_across_a_version_change` |
| 12 | Impact gate names what blocked it in words, not a code | MET | `T/test_impact/test_analysis.py::test_a_block_says_why_in_words` |
| 13 | Gate 2 requires three legs; ONE ACTOR CANNOT SIGN TWO — tested | MET | `T/test_gate2/test_signatures.py::test_all_three_legs_are_required` and `::test_one_person_cannot_sign_two_legs_even_after_a_role_change` |
| 14 | A rejection creates a new version, never an edit to the rejected one | MET | `T/test_gate2/test_signatures.py::test_a_rejection_closes_the_gate_and_a_revision_is_a_new_version`. The function has no API route: see 5a. |
| 15 | Shadow records EVERY difference in full, with the application | MET | `T/test_shadow/test_shadow.py::test_the_shadow_result_is_recorded_but_never_given_to_the_borrower`. Exception when a write fails: see 5a. |
| 16 | Shadow's coverage criterion is explicit, and coverage_reason is given when it is not met | MET | `src/shadow/service.py`; `T/test_shadow/test_shadow.py::test_coverage_names_what_is_missing_and_repeats_do_not_count` |
| 17 | Cohorts cumulative across all four stage pairs — tested | MET | `T/test_rollout/test_rollout.py::test_cohorts_are_cumulative`, 4 cases |
| 18 | Cohort membership identical after a process restart — tested | MET | `T/test_rollout/test_rollout.py::test_cohorts_are_the_same_after_a_restart` |
| 19 | NO timer, scheduler or automatic advance anywhere — I grepped my own package for sleep, schedule, cron and Timer and confirmed it | MET | The search in Section 6 finds nothing; `T/test_rollout/test_rollout.py::test_nothing_in_the_package_can_advance_by_itself` |
| 20 | Advancing returns 409 with a readable blocked_by naming the gate | **NOT MET** | Blocked dependency. On the real store it returns 503, "unavailable". The 409 is seen only against the stand-in. See Section 4. |
| 21 | Rollback is ONE transaction | **NOT MET** | Blocked dependency. The real store has no rollback. Seen only against the stand-in. See Section 4. |
| 22 | Rollback is NEVER gated — a test tries to block it and asserts it succeeds anyway | **NOT MET** | Blocked dependency. The test exists and passes against the stand-in only. See Section 4. |
| 23 | Rollback is NEVER automatic — the package only exposes armed and a reason | MET | The only caller of `rollback()` is the API route a person uses, `src/api/lifecycle.py`; see Section 6. `armed` turning true has been seen only against a stand-in issue list. |
| 24 | Monitors report unknown WITH A REASON rather than a false green | MET | `src/rollout/monitors.py`. Run directly with no stand-in, all four report `unknown` with a reason (command in Section 6). |
| 25 | Mock bank routes by cohort through the single shared evaluate() | **NOT MET** | Blocked dependency. The shared `evaluate()` is proven (`T/test_mockbank/test_app.py::test_the_bank_and_the_shadow_use_the_shared_evaluate`). Routing needs a partial rollout, seen only against the stand-in. See Section 4. |
| 26 | The mock bank response carries the rule, the version AND the source quote | MET | `T/test_mockbank/test_app.py::test_a_decision_carries_rule_version_and_quote_or_says_there_is_none`. The three imported rules have no recorded quote, and the response says so. A real quote in the response has been seen only in the stand-in demonstration. |
| 27 | pytest tests -q shows no failures beyond the four baselines | **NOT MET** | Five fail: the four baselines and List A test 5, which needs the local embedding service. It fails on `main` too. |
| 28 | Every milestone has a report that separates what was verified from what was not | **NOT MET** | One combined report exists, `docs/reports/sudharsan-rollout-engine.md`, not one per milestone, and parts of it are out of date. |

**Totals: 21 MET, 7 NOT MET, out of 28.**

Items 20, 21, 22 and 25 are a blocked dependency, not unfinished work in this branch. Items 1 and 28 are
this owner's. Item 27 is the state of the machine.

## Section 4: Proven against a stand-in, not the real thing

33 test cases carry the `stub_dependency` marker. A pass there is **not** proof of the real part.

**The missing part is the same throughout.** `RuleStore` in `src/store/rules.py` has no
`promote_candidate`, `set_share`, `previous_stable` or `rollback_live`. **`feat/rule-core` is now merged
into `main`, and that did not unblock this:** the four functions are not on `main` either.

| Capability | Stand-in | Real thing it has not been run against | Missing there |
|---|---|---|---|
| Starting a rollout | `tests/standin_rollout_store.py` | `RuleStore` | `promote_candidate` |
| Advancing, holding or lowering a stage, and the 409 refusals | same | `RuleStore` | `set_share`, `previous_stable` |
| Rollback: one transaction, never gated, one audit event | same | `RuleStore` | `rollback_live`, `previous_stable` |
| Sending each borrower to the right version during a partial rollout | same | `RuleStore` | `previous_stable`, and any way to reach a partial rollout |
| Monitors turning green or red during a stage | same | `RuleStore` | `promote_candidate` |
| An open critical issue blocking an advance and arming rollback | `connect_issue_desk` in `tests/lifecycle_helpers.py` | `has_open_critical` in `src/issues` | `src/issues` is not on this branch. On `feat/doc-and-users`, nothing in `src/` calls `set_default_store` when the app starts. |
| The demonstration from draft to rollback | both | both | all of the above |
| Lifecycle API checks for roles, 404, 422 and an unverified quote | same rule store stand-in | `RuleStore` | Nothing: they need none of the four functions, but the test setup uses the stand-in for them too |

**One further piece of evidence, which does not change any result above.** The proposed patch,
`docs/rollout-engine/patches/rules_store_rollout.patch`, was applied to the real `RuleStore` in a throwaway
clone of `24db09b`. The rollout, rule-core and lifecycle API tests gave `65 passed, 6 skipped`. The issue
list was still a stand-in there. The patch is not merged and its owner has not reviewed it.

## Section 5: What is missing

### 5a: missing because of me

| Missing | Where |
|---|---|
| Setup report (item 1) | none exists |
| One report per milestone (item 28) | the combined report still says that the issue list does not exist anywhere and that nothing was pushed |
| `docs/rollout-engine/test-report.md` | `docs/rollout-engine/HANDOVER.md` links to it, but it was never written. Section 2 holds its content. |
| No API route for revising a rejected draft | `revise_rejected` in `src/gate2/signatures.py` is called only by tests |
| Shadow and served decisions can go unrecorded | If the write fails, the borrower still gets a decision and the loss is only logged (`src/mockbank/app.py`, `decide`). A lost shadow difference cannot be reviewed. |
| A rule cannot be backtested again after its rollout completes | The history has no decisions by the new version until it is regenerated |
| Results are not in `artifact.json` | The keys for these steps are empty. Results are stored per rule version and served by the API. No request was written to `docs/contracts/ARTIFACT_REQUESTS.md`. |
| Two older rule versions in the history are synthetic | The repository does not record the earlier wording. Marked in `data/history/MANIFEST.md`. |
| Branch does not contain today's `main` | `12742fe` is not merged in. A trial merge had no conflicts. |
| Loop that checks for teammates' work, and the pull request | not started; the pull request is on hold by instruction |

### 5b: missing because of a dependency on someone else

| Waiting on | Exact function or file | Effect |
|---|---|---|
| **Akash S M** | `promote_candidate`, `set_share`, `previous_stable`, `rollback_live` in `src/store/rules.py` | Every rollout and rollback. Items 20, 21, 22 and 25. |
| **Akash S M** | `PATCH /api/rules/{rule_id}/versions/{n}/status` in `src/api/rules.py` accepts `gates_passed` from the caller | An admin can skip the three signatures. Nothing on this branch prevents it. |
| **Akash S M** | `draft_from_change_intent` in `src/rules/writer.py` | It can write the opposite of the circular. The impact gate blocks the reproduced case. |
| **Akash S M** | `validate_v4_regression` in `src/validation/validators.py` | It passes for any backtest object without reading it. |
| **Denipal** | `src/issues` merged into `main` | The issue check reports "unknown", which blocks every advance. |
| **Denipal** | a call to `set_default_store` when the app starts | Without it the check stays "unknown" after the merge. |
| **Denipal** | a login check in `src/api/issues.py` | Anyone who can reach the server could close a critical issue and so clear the gate. |

Details are in `docs/contracts/REQUESTS.md`.

**Not run, because of the machine:** the container image was not built (Docker is not installed), the
tests that need the local embedding service, and the tests that need the optional model files.

## Section 6: Evidence index

| Claim | Command to run again |
|---|---|
| Section 1 | the commands shown there, with `24db09b` in place of `HEAD` |
| Scope counts | `git diff --name-only origin/main...24db09b \| grep -c "^src/store/"`, and the same for each folder |
| Section 2, both suites | the command in Section 2, on `0dbdab1` and on `24db09b`. About 58 minutes each on this machine. |
| List A on today's `main` | on `12742fe`: `python -m pytest -o addopts= ` followed by the five test ids |
| List C test, alone | `python -m pytest tests/eval/test_held_out_reproducibility.py` on each commit |
| List C was fixed by Akash S M | `git log --format='%h %an %s' 0dbdab1..24db09b -- .gitattributes evaluation` |
| Free memory figures | not reproducible |
| Earlier failures of the two tests that pass here | not reproducible |
| Items 2 and 4 | `python -m scripts.gen_history --check` |
| Items 3 to 18 and 26 | `python -m pytest -o addopts= tests/test_mockbank tests/test_backtest tests/test_impact tests/test_gate2 tests/test_shadow tests/test_rollout -m "not stub_dependency"` |
| Item 19 | `grep -rnEi "sleep\|schedule\|cron\|Timer" src/backtest src/impact src/gate2 src/shadow src/rollout src/mockbank --include=*.py` (prints nothing) |
| Item 20, the 503 on the real store | `python -m pytest -o addopts= tests/test_api/test_lifecycle_api.py -k unavailable` |
| Item 23 | `grep -rnE "\brollback\(" src/api src/rollout --include=*.py` |
| Item 24 | the command below this table |
| Item 27 | the suite command in Section 2 |
| Items 1 and 28 | `ls docs/setup docs/reports` |
| The 33 stand-in cases | `python -m pytest tests -m stub_dependency --collect-only` |
| The four functions are missing on `main` | `git show origin/main:src/store/rules.py \| grep -cE "def (promote_candidate\|set_share\|previous_stable\|rollback_live)"` (prints 0) |
| Patch result in Section 4 | in a throwaway clone of `24db09b`: `git apply docs/rollout-engine/patches/rules_store_rollout.patch`, then `python -m pytest -o addopts= tests/test_rollout tests/test_rules tests/test_api/test_lifecycle_api.py tests/test_api/test_rules_api.py` |
| No startup call to `set_default_store` | `git grep -n set_default_store origin/feat/doc-and-users -- src` |
| `revise_rejected` has no route | `grep -rn revise_rejected src` |
| Missing test report | `ls docs/rollout-engine` |
| Trial merge has no conflicts | `git merge-tree --write-tree 24db09b origin/main` |
| Lint is clean on this branch's Python files | `python -m ruff check $(git diff --name-only --diff-filter=AM origin/main...24db09b \| grep '\.py$')` |

Item 24, with no stand-in:

```
python - <<'PY'
import pathlib, tempfile
from src.rollout.issues_adapter import check_issues
from src.rollout.ledger import Ledger
from src.rollout.monitors import read_monitors
rule = "RULE-MSE-COLLATERAL-01"
ledger = Ledger(pathlib.Path(tempfile.mkdtemp()) / "l.db")
for m in read_monitors(ledger, rule, 8, "2026-01-01T00:00:00Z", check_issues(rule, 8)):
    print(m.name, "|", m.status, "|", m.reason)
ledger.close()
PY
```
