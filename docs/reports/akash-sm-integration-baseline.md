# Integration Baseline — Akash S M (`main` @ `13b197b`)

**Date:** 2026-12-24  
**Machine:** Windows 11, Python `3.11.9` (`.venv`), Node `v23.3.0`  
**`ocria` extra (`liteparse`):** Installed (`liteparse-2.23.4`)  
**Local Ollama:** Installed on `D:\Ollama` (`bge-m3:latest`). Was not running during the initial full baseline run; subsequently started and all 3 Ollama-dependent targets passed (see follow-up section below).  
**Docker:** Not installed on this machine (Docker image build **not verified**)  
**`make`:** Not installed on this machine (raw commands used)

## Summary Numbers (Exact)

| Check | Result | Duration |
|---|---|---|
| `pytest tests -q -rfEs` (initial full run, Ollama off) | **619 collected — 614 passed, 3 failed, 2 skipped** | `30m29s` |
| Ollama follow-up (`test_layer5_policy_topic_guard_prevents_prepayment_mismatch`, `test_embedders.py`, `test_loader_b6.py`) | **14 passed, 0 failed, 0 skipped** | `49s` |
| `cd web && npm run typecheck` | **0 errors** | — |
| `cd web && npm run lint` (`--max-warnings 0`) | **0 errors, 0 warnings** | — |
| `cd web && npm run test -- --run` | **11 files, 53 passed** | `22.85s` |
| `cd web && npm run build` | **built cleanly** | `21.52s` |
| Playwright Chromium (`-c e2e/playwright.config.ts --project=chromium`) | **41 passed, 2 failed, 2 skipped** | `20.6m` |

> Note: On this machine, a user-level `C:\Users\akash s.m\AppData\Local\Programs\Python\Python311\py.py` (imports `pygame`) shadows `py` when invoking bare `python -m pytest` or `e2e/seed_api_data.py`. Pytest was invoked with `site-packages` prepended to `sys.path`, and Playwright used `$env:PYTHONPATH = "$PWD\.venv\Lib\site-packages"` and `$env:PLAYWRIGHT_BROWSERS_PATH = "D:\ms-playwright"` (Chromium build `v1148`).

## Python Failures & Skips

### Pre-existing Code Failures (2)
1. `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` (pre-existing OCR baseline)
2. `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` (pre-existing OCR baseline)

### Resolved by Starting Ollama (originally 1 fail, 2 skipped)
With `D:\Ollama\ollama.exe serve` running (`OLLAMA_MODELS=D:\Ollama\models`, `bge-m3:latest` available at `http://127.0.0.1:11434/api/tags`), re-running all three affected targets returned **`14 passed, 0 failed, 0 skipped`** (`49s`):
1. `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` — **PASSED** (previously failed only because Ollama was not running)
2. `tests/test_knowledge/test_embedders.py` (previously skipped at line 112) — **PASSED**
3. `tests/test_knowledge/test_loader_b6.py` (previously skipped at line 207) — **PASSED**

So the true code-level baseline failure count is **2 pre-existing OCR failures** (0 Ollama-related failures or skips).

> Both `tests/eval/test_held_out_reproducibility.py` and `tests/test_api/test_issue_rollback.py` (PR #28) **passed** on this baseline. Zero `ocria` tests skipped.

## Playwright Chromium Failures & Skips

### Failed (2)
1. `e2e/edge-hover-label.spec.ts:80:7` — `Edge hover tooltip sits on top layer with no node overlap at 1280x720` (`33.4s`). Passed at `1440x900` and `1920x1080`.
2. `e2e/users-issues-rollout.spec.ts:23:7` — `Timed out 10000ms waiting for expect(getByRole('button', { name: /Stage 50 percent/i })).toBeDisabled()` at line 52. Root cause: `e2e/seed_api_data.py` seeds no active rollout (`rollout.value: null`), so the stage buttons remain enabled.

### Skipped (2)
1. `e2e/perf.spec.ts:28:7` (`webgl=true`)
2. `e2e/perf.spec.ts:28:7` (`webgl=false`)

## Not Verified
- Firefox Playwright project (not run).
- `e2e/perf.spec.ts` (skipped).
- Docker image build and `import liteparse` inside container (Docker not installed).
