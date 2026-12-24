# Studio UI — report

Branch `ui/studio` (worktree `../ui-studio`), from `ui/production` @ `102dbec`, on top of the
integrated backend `66e3302`.

| Milestone | Commit |
|---|---|
| M0 | `4d6aff4` |
| M1–M2 | `7547430` |
| M3 | `c15d661` |
| M4 | `8ce9560` |
| M5 | `1dfba16` |
| M6 | `207e0e2`, `6014908`, `16c376c`, and this report |

## 1. Summary

1. **Built.** A new, developer-facing UI ("circular studio") replaces the old look and navigation.
   It has:
   - Jost and JetBrains Mono, a white base, the signature gradient on accents only, glass over an
     ambient mesh and a persistent three.js space.
   - Full-viewport scenes with zoom-in/zoom-out navigation and no page scroll. Every scene has a
     URL and breadcrumbs; there is a ⌘K palette and keyboard shortcuts.
   - The scenes: Command Center (12 real KPIs and 5 charts), New Analysis (3D page stack, then the
     dive), Live Pipeline (real-event graph with particles, page carousel, event console), Page
     Inspector (router signals, thresholds, bbox overlay) and Run Review (obligations,
     comparisons, change intents with accept/reject, gaps, audit).
2. **Real data only.** Every number on screen comes from a real run; anything the backend does not
   report reads "not reported by backend". New API read models live in `src/api/studio.py`. They
   only read artefacts or call the backend's own functions: `measure`, `route`,
   `render_page_png_bytes` and `record_decision_2`.
3. **Tests.** API 49/49, unit 19/19, E2E 16/16 on Chromium and Firefox, and the backend suite is
   unchanged by name. axe finds 0 serious or critical issues and no scene scrolls. Initial JS is
   145.6 KB gzipped.
4. **Not met:**
   - Lighthouse performance on the Command Center: median **87** (target ≥ 90; Run Review: 91).
   - Live Pipeline with 200 clauses streaming: **49–52 fps** on a real GPU (target ≥ 55).
   - The 65-page synthetic circular and `synthetic_rbi_msme_amendment_2p.pdf` are not in the
     workspace.
   - Policy comparisons stay `not_compared_missing_policy` (no Local service `embedding-model-a`).
5. **Backend:** not one line changed. The proof is in §6.

## 2. Inventory findings and backend gaps

Full inventory: [ui-studio-inventory.md](ui-studio-inventory.md). It lists every metric per run,
document, page, clause, obligation, agent call, check, comparison and change intent, with field,
file and real example. It also covers where each Track A page diagnostic comes from, the
live-event order, and what existed before.

Backend gaps. The UI shows "not reported by backend" or labels these honestly; none are invented:

| Gap | How the Studio handles it |
|---|---|
| a1/a2 run all batches concurrently and log once | HUD shows `clauses —/N` and "a1 per-clause progress: not reported by backend (batches report once)"; no clause counter is simulated |
| Particles between agents | Spawned only from real events received live: C1 per quote, then the Layer 4–6 events per obligation. Never on replay; none during a1/a2 batches |
| Per-call metrics (latency, tokens, retries, fallback alias) | Only in `llm_records` at run end. Node cards say "reported at run end" during the run, then show real values |
| `PageSignals` not persisted by a run | Recomputed by the API with the backend's own `measure()`/`route()` on the run's PDF, in a child process, and cached |
| Fragments outside clauses (stripped headers and footers) | Not in the artefact, so not drawn |
| Debate transcript | Only advocate argument, challenger argument, reasoning, ruling and confidence |
| `threshold_differs` / `scope_differs` | Do not exist. The real C5 kinds are `threshold_moved, condition_absent, exception_missing, action_differs, date_differs` |
| "Gap flags (`mid`)" | `mid` (A6) drafts change intents. Coverage flags come from `C3_coverage` and are labelled that way |
| Page "reviewed" ticks | No backend concept. Stored by `src/api` in a hash-chained `reviews.jsonl`, logged as a user action |
| Policy comparisons | Need Local service `embedding-model-a` (not installed), so `not_compared_missing_policy`. Shown as a dashed grey `not_compared`, never as `[]` |

## 3. Screens and recordings

All screens are at **1440×900** and **1920×1080** in
[ui-studio-evidence/screens/](ui-studio-evidence/screens/), produced by
`web/scripts/studio-shots.mjs`:

| # | Scene |
|---|---|
| 01 | Sign in |
| 02 | Command Center |
| 03 | New Analysis (empty) |
| 04 | New Analysis after drop (3D stack, validation facts, sha256, reference chips) |
| 05 | Live Pipeline |
| 06 | Run Review: obligation detail (quote on page, a1 vs a2 diff, debate) |
| 07 | Comparisons |
| 08 | Change intents |
| 09 | Gaps |
| 10 | Audit |
| 11 | Page Inspector (digital) |
| 12 | Page Inspector (scanned, with fragment hover) |
| 13 | ⌘K palette |

All scenes report `scrollHeight == innerHeight` and no console errors.

Recordings (local in `docs/ui-studio-evidence/video/`, not committed because of size; re-create
with `web/scripts/studio-video.mjs`):

- `01-transitions.webm` (3.5 MB): Command Center, zoom into Comparisons, Esc, zoom into Page
  Inspector with bbox hover, Esc, ⌘K to F-001, ←/→, Esc.
- `02-full-flow-real-run.webm` (50 MB): sign in, New Analysis drop (3D stack), Start (dive),
  **real** Live Pipeline run `r-da96096c8deb056e`, surface into Run, F-001, change intents,
  audit. It is about 8 minutes, not the requested 60–90 s, because the real backend run took
  420 s. The headless toolchain has no video encoder to trim it.

Before/after from the quality gate, fixed scene by scene:
- text running together in KPI tiles
- gradients invisible on flat lines
- the donut legend cut off
- truncated boolean chips
- the 3D stack under the New Analysis text
- page text over the moving carousel without a scrim
- 12-hour times wrapping in the console
- a5 shown active while a4 was still arguing
- raw values missing for developers (change intents, audit)
- thumbnails clipped
- buttons wrapping

## 4. Results

### 4.1 Tests

| Suite | Result |
|---|---|
| API `pytest tests/test_api` | **49 passed**. Includes 9 Studio tests: metrics real-or-null on a real run, trend, page diagnostics equal to the backend's own `measure()`/`route()`, page PNG, technical obligations, calls by slot, persisted review ticks, no model/provider/library/key names in any Studio response, and `SHOW_MODEL_IDS=true` reveals model IDs but never keys |
| Unit (Vitest) | **19 passed**: reducer on both real recorded streams; pipeline node state at run end, mid-run and on failure; particles only from real event kinds; depth navigation; "not reported by backend"; empty and real charts; status never colour alone; WebGL and reduced-motion fallbacks |
| E2E (Playwright, Chromium + Firefox) | **16 passed** ([e2e-run.txt](ui-studio-evidence/e2e-run.txt)): Command Center KPIs and run switch; palette jump, ←/→ and Esc zoom-out; New Analysis sha256; Live Pipeline replay and refresh; Page Inspector bbox hover and persisted tick; accept a change as a second approver, then Audit shows `CH-00x: approved`; reduced motion (no canvas); WebGL disabled (mesh fallback); axe and no page scroll on every scene |
| Backend suite (unchanged code) | 354 tests: 336 passed, 9 skipped, 9 failed. **The 9 failures are identical by name to the baseline** (environment: no Local service, no `ocria` extra or OCR weights, a cache-dependent eval). 1,490.7 s |

### 4.2 Live runs (real, through the Studio)

| Run | File | Duration | AI calls (live / cache) | 429 | Events |
|---|---|---|---|---|---|
| `r-071dff9103d550bf` (M3 acceptance, mid-run refresh) | 2-page scanned | 535.2 s | 19 / 6 | 0 | 123 |
| `r-da96096c8deb056e` (recorded full flow) | 2-page scanned | 420.0 s | 18 / 6 | 0 | 123 |
| `r-77a9aa6852f0a2a1` (API, during reporting) | 2-page digital | 587.4 s | 20 / 6 | 0 | 110 |
| 65-page synthetic | not available | — | — | — | — |

### 4.3 Performance

| Target | Result | Status |
|---|---|---|
| Initial JS without the 3D chunk < 300 KB gz | **145.6 KB** (index 54.4, react 49.8, motion 41.4); three.js 214 KB gz and pdf.js 103 KB gz lazy | met |
| Lighthouse ≥ 90 perf on Command Center | median **87** of 3 (88, 86, 87); a11y **100**; best practices **100**; LCP 3.0 s, TBT 250 ms (mobile, simulated) | **not met** (−3) |
| Lighthouse ≥ 90 perf on Run | median **91** of 3 (91, 91, 91); a11y **100**; best practices **100** | met |
| Live Pipeline ≥ 55 fps with 200 clauses | GPU browser: **49.2** (WebGL), **51.4–52.2** (fallback); headless software: 26.6–38. Idle on GPU: 72 fps (was 42 before fixes) | **not met** |

Fixes made while profiling:
- **Lighthouse 51 → 87 and 48 → 91.** WebGL is no longer created on the first-load critical path;
  the canvas mounts on first interaction or when a scene needs it, and renders on demand when
  idle. Latin-only fonts. The hero renders from `/metrics` without waiting for the run list.
  Numbers roll only when they change.
- **Live Pipeline idle 42 → 72 fps.**
  - no backdrop blur on large panels over the moving carousel
  - SVG particles without filters
  - memoised console rows
  - compositor-only ring and mesh drift
  - live renders batched at about 8 Hz

Evidence: [lighthouse/](ui-studio-evidence/lighthouse/),
[perf-live-200-clauses.json](ui-studio-evidence/perf-live-200-clauses.json).

### 4.4 Accessibility

- **axe** (`@axe-core/playwright`) finds **0 serious or critical** issues on every scene in both
  browsers.
- **Lighthouse accessibility** is 100 on both pages measured.
- **Keyboard path:**
  - ⌘K, or the palette button
  - Esc zooms out
  - ←/→ steps through pages and obligations
  - `?` opens shortcuts
  - tabs, rows and ticks are buttons
  - scroll panels are focusable
  - focus ring is the gradient violet, 2 px
- **Contrast** is AA on glass and white:
  - tertiary ink is darkened to #6B7080
  - status colours used as text switch to AA shades (#047857, #B91C1C, #B45309)
  - fills, borders and icons keep the brand values

## 5. Open issues, ranked

| # | Severity | Issue | Next step |
|---|---|---|---|
| 1 | High | Policy comparisons cannot run (no Local service `embedding-model-a`), so two of the three comparisons are always `not_compared` | Install Local service and pull `embedding-model-a`, or have the backend accept another embedder (backend change, outside this order) |
| 2 | Medium | Live Pipeline 49–52 fps (target 55) with 200 clauses streaming on this laptop's GPU | Move particles to a single canvas layer or CSS `offset-path` (compositor). Virtualise the console. Drop framer springs on counters during streams. Profile in DevTools on target hardware |
| 3 | Medium | Command Center Lighthouse median 87 (target 90) | Split framer-motion out of the first paint (CSS for the stagger), prefetch `/metrics` in parallel with the JS, reduce Radix tooltip instances on tiles |
| 4 | Medium | The 65-page synthetic circular and the named 2-page synthetic are missing, so the large-document live run was not done | Provide the files; the Page Inspector and carousel are tested with the 161-page PDF only via upload classification |
| 5 | Low | The full-flow recording is about 8 min, not 60–90 s (real backend duration; no video encoder available to trim) | Trim with ffmpeg on a machine that has it |
| 6 | Low | Bundle chunk warnings for three.js and pdf.js (lazy) | Fine for lazy chunks; can be split further |
| 7 | Low | `SHOW_MODEL_IDS=true` reveals model IDs in Studio views only. The older plain-language endpoints always hide them | By design: internal flag |

## 6. Proof

```
$ git diff --stat 66e3302 -- src ':!src/api'
(empty)
```

Studio changes live only in `src/api/` (adapter), `web/`, `tests/test_api/`, `web/tests/`, `e2e/`
and `docs/`. The existing Streamlit UI (`src/ui/`) is untouched.
