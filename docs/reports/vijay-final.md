# Vijay: final report (24 December 2026)

All work below is on `main`. Runs were on Vijay's Windows 11 laptop.

## What merged

| PR | What | Commit | Merge commit |
|---|---|---|---|
| #15 | P0: status route can no longer promote to live | `e7f35c5` | `399447e` |
| #17 | `make install` includes ocria; `make docker-up` creates a dev secret | `5671a33` | `ba7c140` |
| #16 | VINCARA OS wordmark and tagline | `ed2cc22` | `2f48bfe` |
| #19 | Run artefacts record aliases, not provider or model names | `6562f81` | `af2cef5` |
| #20 | Top bar fits from 1024px; branding leftovers | `b0eabc8` | `e684993` |
| #21 | `users add` no longer hangs without a terminal | `1085aaf` | `0b26b07` |

#18 (aliasing names across documents) was closed without merging: the repository is public by
decision, so editing documents does not remove the names.

## Behaviour changes others need to know

- Promotion to live goes only through `PATCH /api/rollout/{id}/stage`: 5, 25, 50, 100, at least
  2 minutes per stage, green monitors.
- **With an empty issue list, nothing can be promoted.** At least one issue must have been reported.
- `allow_supersede` is gone. Retiring the live version needs `withdraw_rule: true`.
- New runs record `service-a-3`, `model-<hash>`, `live_service_a`. Old runs still load.
- Below 1440px the user chip shows only the initial; below 1280px "New analysis" shows as `+`.
- Local account: see the commands in `docs/ui-prod-runbook.md`.

## Post-merge confirmations (after #15, #17, #16)

| Check | Result |
|---|---|
| Status route, shadow -> live | 409, code `use_rollout` (test in `tests/test_api/test_rules_api.py`) |
| `allow_supersede` | 422 (same file; 5/5 passed on `main`) |
| `grep promote_candidate` under `src/api/` | no matches |

## Verification

### Python: `python -m pytest tests -q -rfEs`, at `e684993`

592 tests: **580 passed, 3 failed, 9 skipped**, 0 errors, 31 minutes. Both `live_ollama` tests passed.

Failures, all seen before this work:

- `tests/eval/test_held_out_reproducibility.py::test_held_out_benchmark_manifest_checksums_and_offline_reproducibility`
  (this clone has old line endings on disk; it passed earlier in a clean checkout, not rechecked today)
- `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding`
- `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` (1 of 244 lines below the 0.85 gate)

Skips: 7 need ocria-nano weights (not on this machine); 2 say the rule store now has the rollout
operations.

#21 merged after that run. `tests/test_api` plus `tests/test_audit_alias.py` at `0b26b07`:
71 passed, 1 skipped, 0 failed. The full suite was not rerun at `0b26b07`.

### Web, at `e684993` (no web changes since)

typecheck, lint and build passed; vitest 50/50.

### Playwright, at `0b26b07`

| Project | Passed | Failed | Skipped |
|---|---|---|---|
| chromium | 42 | 0 | 2 (perf) |
| firefox | 42 | 0 | 2 (perf) |

`e2e/users-issues-rollout.spec.ts` was left out on purpose (blocked at line 47).
An earlier Firefox failure in `colour-cleanup` ("multiple brand fills" on the page inspector) did
not recur. Why is not known, so treat it as possibly intermittent.

### Performance: `E2E_PERF=1`, chromium, run once. **Failed, no frame times**

- `e2e/perf.spec.ts:28` with `webgl=true`
- `e2e/perf.spec.ts:28` with `webgl=false`

Both stop at line 79, before measuring. The spec writes 224 events and waits for the text
"224 events"; the header counts only sealed events and showed "222 events". The assertion looks
out of date. Nothing was tuned or changed.

### Screens

`/`, `/runs/:id`, `/runs/:id/live`, `/users`, `/admin`, `/dashboard`, `/design` at 1024, 1280 and
1440: full wordmark and page title, no overlapping controls, checked by measurement and by eye.
Widths below 1024: not verified.

## Not done, or not verified

| Item | Why |
|---|---|
| `users-issues-rollout` to completion, including the analyst role boundary | Waiting for Akash S to mount `<IssueQueue />` in `AdminPage.tsx` |
| Frame times | Perf spec fails before measuring (above) |
| Docker image build and containers, `import liteparse` inside them | No Docker daemon on this machine |
| ocria-nano OCR tests | Weights not downloaded |
| Aliasing in a real pipeline run | Checked with stubbed tests only; no live AI run was made |
| A local account on this laptop | Not created: no password was chosen for anyone |

## Still carrying provider or model names

Config, code, tests, documents and git history (accepted: the repository is public). Also artefacts
that #19 does not reach: recorded test fixtures (hash-chained), run files written before #19, the
LLM cache, evaluation script outputs, and `embedder_backend_id` in
`docs/evidence/policy-drift/live_ollama_policy_check.json`.

## Open for others (not fixed)

The first three are carried over from the earlier state report and were not rechecked today.

- `src/api/admin.py`: the four summary functions it looks for do not exist, so those `/admin`
  sections are always empty; the "not yet merged" message is out of date.
- `web/src/components/IssueQueue.tsx` sends `{action, reason}`; `src/api/issues.py` reads `actor`.
- `src/api/users_demo.py`: `set_decision_fetcher` is never called, so demo user pages show no decision.
- `e2e/perf.spec.ts:79`: the event-count assertion above.
