# Test report: this branch against `main`

**No regressions.** Every test that fails on this branch also fails on `main`.

| | Collected | Passed | Failed | Skipped |
|---|---|---|---|---|
| `main` at `0dbdab1` | 403 | 388 | 6 | 9 |
| this branch at `24db09b` | 519 | 501 | 5 | 13 |

Both ran on the same machine at the same time. `main` later moved to `12742fe`. The five failures were run
there as well and all fail; the full suite was not run there. A repeat run of this branch after merging
`12742fe` was cut off at 172 tests with no failures. Only documents have changed since `24db09b`.

## Failures

| Test | `main` | This branch | Cause |
|---|---|---|---|
| `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_cascade_runs_fallback_once_and_escalates_on_double_failure` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` | fails | fails | known baseline |
| `tests/test_docintel/test_ocr.py::test_quality_gate_fails_on_single_low_confidence_cell_in_fifty_cell_stub` | fails | fails | known baseline |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` | fails | fails | local embedding service not running |
| `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility` | fails at `0dbdab1`, passes at `12742fe` | passes | wrong checksums, fixed by Akash S M |

`test_stage5_real_track_a_non_groundable_fragment_fails_c1` had failed on this branch in earlier runs, with
other tests using the machine. It passes on both sides here.

## Tests that use a stand-in

33 test cases carry `@pytest.mark.stub_dependency`. **A pass there does not prove the real part.**

| File | Cases | Stand-in |
|---|---|---|
| `tests/test_rollout/test_rollout.py` | 19 | rule store with the four missing functions, and an issue list |
| `tests/test_rollout/test_issues_adapter.py` | 9 | issue list |
| `tests/test_api/test_lifecycle_api.py` | 5 | rule store; the demonstration also uses an issue list |

List them with `python -m pytest tests -m stub_dependency --collect-only`.

## Skipped

Nine tests skip on both sides: seven need optional model files and two need the local embedding service.
Four more skip on this branch only: three wait for the issue list, and the demonstration with no stand-ins
waits for the rule store functions.

Commands, evidence and the remaining gaps:
[susai-rollout-engine-completion.md](../reports/susai-rollout-engine-completion.md).
