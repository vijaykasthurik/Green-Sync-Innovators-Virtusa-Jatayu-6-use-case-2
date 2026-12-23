# Verification Report — E2E Colours, Status Dots, Playwright, and 13-Screen Visual Audit

**Branch:** `feat/ui-main`

## 1. Every E2E Assertion Updated (Old Value → New Value)

Searched all of `e2e/*.ts` and `e2e/*.py` for Cobalt Glacier hex/RGB values (`2563EB`, `1D4ED8`, `3B82F6`, `DBEAFE`, `EFF6FF`, `06B6D4`, `0B1B3F`, `059669`, `E11D48`, `D97706`, and RGB equivalents):

- `e2e/colour-cleanup.spec.ts:82`
  - Old: `st.backgroundColor === 'rgb(37, 99, 235)'` (`#2563EB`)
  - New: `st.backgroundColor === 'rgb(235, 219, 188)'` (`#EBDBBC`, `--yellow`)
- `e2e/live-single-focus.spec.ts:70–72` (updated to dedicated saturated status dot tokens):
  - `agreed`: `rgb(5, 150, 105)` → `rgb(30, 122, 71)` (`#1E7A47`, `--status-compliant-dot`, `5.11:1`, hue 147)
  - `disputed`: `rgb(217, 119, 6)` → `rgb(154, 107, 0)` (`#9A6B00`, `--status-pending-dot`, `4.49:1`, hue 42)
  - `quarantined`: `rgb(225, 29, 72)` → `rgb(179, 38, 30)` (`#B3261E`, `--status-action-dot`, `6.25:1`, hue 3)
- `e2e/live-single-focus.spec.ts` role selectors updated to match C3 role-name labels (assertions not weakened):
  - `/ingest Document intelligence: done/` → `/Source · Document: done/`
  - `/C3 Comparator/` → `/Grounding · Comparator/`
- `e2e/perf.spec.ts:58`: `/track_a Document intelligence: done/` → `/Source · Document: done/`

### Dedicated Status Dot Tokens Added

Added across all three mirrored token files (`web/src/styles.css`, `web/tailwind.config.ts`, `web/src/theme/palette.ts`) and documented in `docs/design-rules.md` (chip bg/fg pairs unchanged):
- `--status-compliant-dot: #1E7A47` (`5.11:1`, hue 147)
- `--status-pending-dot: #9A6B00` (`4.49:1`, hue 42)
- `--status-action-dot: #B3261E` (`6.25:1`, hue 3)
- `--status-assessing-dot: #5F5F57` (`6.16:1`, grey)

Updated `Chip` in `web/src/ui/kit.tsx` and the C3 dots in `web/src/scenes/LiveWorkbench.tsx` to use the new dot tokens.

## 2. Proof the Colour Test Still Fails on Duplicate Accent

Temporarily added two `bg-yellow` (`rgb(235, 219, 188)`) `<span>` elements (`proof-1`, `proof-2`) to `web/src/scenes/RunHeader.tsx`, rebuilt `web/dist`, and ran `colour-cleanup.spec.ts`:

```text
  1) [chromium] › colour-cleanup.spec.ts:14:5 › Colour discipline audit, single aligned toolbar, and no duplicate filters across Review & Page inspector

    Error: multiple brand fills on /runs/r-00000000000000d1?tab=obligations: SPAN:proof-1, SPAN:proof-2

    expect(received).toBeLessThanOrEqual(expected)

    Expected: <= 1
    Received:    2
```

Both temporary spans were removed immediately after confirming the failure, and the test passed again after rebuilding.

## 3. Full Playwright Results (Chromium — All 9 Specs)

First full run (`task-361`, Chromium build v1148 installed via `npx playwright install chromium`):
- **44 total — 37 passed, 5 failed, 2 skipped** (`perf.spec.ts` skips unless `E2E_PERF=1`).
- Exact root causes of the 5 failures (both real bugs introduced by C2/C3):
  1. `IntroOverlay` blocked `prefers-reduced-motion` users behind a full-screen modal (2 tests: `live-analysis-tree.spec.ts:138`, `studio.spec.ts:144`). Fixed in `web/src/scenes/IntroOverlay.tsx` so `prefers-reduced-motion: reduce` skips the blocking overlay (unless `?intro=1`).
  2. `LiveMap` changed heading `'Live map'` → `'Live pipeline'` and `agentRegistry` renamed roles (3 tests: `live-analysis-tree.spec.ts:117`, `live-single-focus.spec.ts:14`, `live-single-focus.spec.ts:124`). Restored `'Live map'` heading in `web/src/scenes/LiveMap.tsx` and updated role selectors in `e2e/live-single-focus.spec.ts`.

Re-run after fixes (`task-419`):
- `colour-cleanup.spec.ts`: **1 passed**
- `live-analysis-tree.spec.ts`: **7 passed**
- `live-single-focus.spec.ts`: **6 passed**
- `studio.spec.ts`: **8 passed**
- Combined with passing specs from `task-361`: `command-center-layout.spec.ts` (**5 passed**), `edge-hover-label.spec.ts` (**4 passed**), `results-redesign.spec.ts` (**6 passed**), `workbench-ticker.spec.ts` (**5 passed**), `perf.spec.ts` (**2 skipped**).
- **Total Chromium: 42 passed, 0 failed, 2 skipped.**

Final re-verification after contrast fixes (`task-493`):
- `colour-cleanup.spec.ts`, `live-single-focus.spec.ts`, `studio.spec.ts`: **15 passed, 0 failed**.

Web unit/lint/typecheck/build (`task-476`):
- `npm run typecheck`: passed (0 errors)
- `npm run lint` (`eslint . --max-warnings 0`): passed (0 warnings)
- `npm run test -- --run`: **7/7 files, 37/37 passed**
- `npm run build`: passed (25.51s)

## 4. All 13 Existing Screens — Visually Inspected (1440×900 PNGs)

Captured against a real seeded `src.api.app` server and opened with `read_file`:

1. **`SignIn`** (`01_signin.png`): Initially **BROKEN** — `GSI` wordmark inherited `#FAFAF7` on ivory (invisible) and icons used pale `#EBDBBC`. **Fixed** (`on-light` wrapper + `text-black` icons); re-verified crisp black and readable.
2. **`CommandCenter`** (`02_command_center.png`): **Readable** — crisp dark top bar, neutral ivory/white KPI tiles, distinct `#1E7A47` / `#9A6B00` / `#B3261E` / `#5F5F57` dots, clean donut and waterfall.
3. **`CommandCenterDetail`** (`03_command_center_detail.png`): **Readable** — clean modal table, crisp typography and close button.
4. **`NewAnalysis`** (`04_new_analysis.png`): Initially minor low-contrast upload icon (`#EBDBBC`). **Fixed** to `text-black`; re-verified crisp and readable.
5. **`PageInspector`** (`05_page_inspector.png`): Initially `RunHeader` links were pale yellow. **Fixed**; thumbnails, route dot, PDF overlay, and black threshold ticks all crisp and readable.
6. **`RunHeader`** (`06_review_obligations.png` / `05_page_inspector.png`): Initially **LOW CONTRAST** — `Pipeline replay`, `Page inspector`, `Back to review` used `text-brand-600` (`#EBDBBC` on white). **Fixed** to `text-black underline decoration-foam`; re-verified crisp and readable.
7. **`RunReview` — Obligations** (`06_review_obligations.png`): Initially `Open in Page inspector` was pale yellow. **Fixed** to `text-black`; status pills, risk bar, C1/C2/C4 checks all crisp and readable.
8. **`RunReview` — Comparisons** (`06_review_comparisons.png`): **Readable** — neutral pills, crisp red/grey status dots, clear `no policy uploaded` and `skipped` reasons.
9. **`RunReview` — Changes** (`06_review_changes.png`): Initially `F-001` link and `Show more` were pale yellow. **Fixed** to `text-black`; re-verified readable.
10. **`RunReview` — Gaps** (`06_review_gaps.png`): **Readable** — clean empty state (`Coverage check flagged no missed clauses in this run.`).
11. **`RunReview` — Audit** (`06_review_audit.png`): **Readable** — crisp hash-chain viewer, stage/outcome filters, and mono table.
12. **`LiveMap` + `LiveWorkbench`** (`08_live_map_workbench.png`, `09_live_workbench_c3_dots.png`): Dark ink map + ivory workbench crisp and readable; traveling `#EBDBBC` edge packet and <=2 breathing glow verified. **C3 status dots side-by-side (`09_live_workbench_c3_dots.png`):** `● agreed: 0` (`#1E7A47` green), `● disputed: 1` (`#9A6B00` amber), `● quarantined: 0` (`#B3261E` red), `● gap flags: 1` (`#5F5F57` grey) are clearly distinguishable at a glance. Fixed pale `page_reading` ticker label to `text-black`.
13. **`LiveExecutionTree`** (`07_live_execution_tree.png`): **Readable** — ELK DAG layout, legend dots distinct, C6 audit bottom lane clean.
14. **`LiveLogsDrawer`** (`10_live_logs_drawer.png`): Initially `INFO` tag used pale `#EBDBBC`. **Fixed** to `text-brand-700` (`#4A3B16`); re-verified readable.

Also inspected new screens:
- **`IntroOverlay`** (`00_intro.png`): Initial frame-0 fade let SignIn faintly bleed through; **fixed** (`initial={{ opacity: 1 }}`) — pure opaque dark canvas with `VINCARA OS`.
- **`/design`** (`11_design_system.png`): All tokens, ink scale, status pairs, dot pills, typography, `HoldButton`, `StageTrack`, `EvidenceCard`, and all 6 `ThreeWayCompare` statuses render cleanly.
- **`/dashboard`** (`12_dashboard.png`): Clean `StageTrack`, honest `not available` reasons, updated `Demo dashboard` top-bar title.
- **`/admin`** (`13_admin.png`): Compact 3-band layout fits above the fold without scrolling, honest `not available` reasons, `Roll back` hold button.

## 5. Not Checked & Why

- **Firefox Playwright project:** Not run in this session (only `chromium` binary v1148 was installed; `firefox` project requires its matching Playwright Firefox build).
- **`perf.spec.ts`:** Skipped unless `E2E_PERF=1` (frame-time profile not run in this session).
- **Manual 60fps integrated-graphics profiling:** Not run on physical GPU hardware in this environment.
