# Workbench Log Ticker Fix Report

## 1. Cause Found (Step 1 — 1280×800 CSS px)

### Measured DOM Rects (Before)
At `1280×800` during the `ingest` step (`r-000000000000005c`, OCR page):
- `header`: `top=243, bottom=299, height=56`
- `body`: `top=299, bottom=654, height=355`
- `ticker`: `top=654, bottom=713, height=59` (variable height, grew with stacked lines)
- `pagesPanel`: `top=319, bottom=634, height=315`
- `previewBox`: `top=332, bottom=621, height=289`

### Root Causes (`web/src/scenes/LiveWorkbench.tsx`)
1. **Flex column without `overflow-hidden` on body**: `WorkbenchPane` (`LiveWorkbench.tsx:515`) used `flex h-full min-h-0 flex-col` instead of a 3-row CSS grid, and the agent view container (`LiveWorkbench.tsx:534`, `min-h-0 flex-1 p-5`) lacked `overflow-hidden`. Inside `IngestWorkbench`, the right diagnostics column (`LiveWorkbench.tsx:168`) also lacked `min-h-0 overflow-hidden`.
2. **Stacked 5-line ticker**: `CompactTicker` (`LiveWorkbench.tsx:54-112`) stacked up to 5 historical log lines (`space-y-0.5`), increasing the bottom row height and visual clutter.
3. **Unclipped OCR scan glow**: In `IngestWorkbench` (`LiveWorkbench.tsx:131`), the inner page preview box (`style={{ aspectRatio: '612 / 792' }}`) had no `overflow-hidden` and its scan-line child (`LiveWorkbench.tsx:158`, `h-8`) animated `top: ['0%', '90%', '0%']`, allowing the red OCR glow (`90% + 32px > 100%`) to bleed below the page preview container.

## 2. What Changed

- **3-row CSS grid (`web/src/scenes/LiveWorkbench.tsx`)**:
  - `WorkbenchPane` (`Glass[data-workbench-pane]`) uses `grid h-full min-h-0 grid-rows-[56px_minmax(0,1fr)_48px] overflow-hidden`.
  - Row 2 (`[data-workbench-body]`) has `min-h-0 overflow-hidden p-5`. Inner columns of `IngestWorkbench`, `ExtractorWorkbench`, `ComparatorWorkbench`, and `DebateWorkbench` enforce `min-h-0 overflow-hidden`.
  - `IngestWorkbench` page preview (`[data-ocr-preview]`) has `relative h-full max-h-full max-w-full overflow-hidden rounded-[12px]`, and the red OCR scan beam (`[data-ocr-scan]`, `h-6`) animates `top: ['2%', '80%', '2%']` strictly inside `[data-ocr-preview]`.
- **Single-line queued ticker (`SingleLineTicker` in `web/src/scenes/LiveWorkbench.tsx`)**:
  - Replaced the 5-line `CompactTicker` and removed `TICKER_OPACITY` (no dead code).
  - Row 3 (`[data-workbench-ticker]`) is `h-12 min-h-0 overflow-hidden border-t border-line bg-surface-subtle/90 px-5 flex items-center justify-between gap-4` with `View logs` on the right.
  - Displays only the latest log line (`mono text-[13px] truncate`, full text in `title` tooltip, format `HH:MM:SS.mmm  event_name  human text`).
  - Queues incoming events with a FIFO queue and minimum **350 ms** dwell per line (never dropping events), animating `y: 100% -> 0%` / `0% -> -100%` over **160 ms** `easeOut` (instant swap under `prefers-reduced-motion`).

### Measured DOM Rects (After, 1280×800)
- `body`: `top=299, bottom=665, height=366`
- `ticker`: `top=665, bottom=713, height=48` (strictly non-overlapping)
- `pagesPanel`: `top=319, bottom=645, height=326` (inside `body`)
- `preview`: `top=332, bottom=632, height=300`
- `scan`: `top=338, bottom=362, height=24` (strictly inside `preview`)

## 3. Test Results

| Check | Result |
|---|---|
| `npm run typecheck` | Passed |
| `npm run lint` (`--max-warnings 0`) | Passed |
| `npm test -- --run` (`runState.test.ts`, `studio.test.tsx`, `workbenchTicker.test.tsx` 30-event burst) | 3 files, 20 tests passed |
| `npm run build` | Succeeded |
| Playwright `1280×720` no-overlap & single-line + OCR clip | Passed |
| Playwright `1440×900` no-overlap & single-line + OCR clip | Passed |
| Playwright `1920×1080` no-overlap & single-line + OCR clip | Passed |
| Playwright `125%` display scaling (`1280×800`, `deviceScaleFactor: 1.25`) | Passed |
| Playwright `150%` display scaling (`1280×800`, `deviceScaleFactor: 1.5`) | Passed |
| Playwright `live-analysis-tree.spec.ts` (7 tests) | 7 passed |

## 4. Evidence

- Before screenshot: `docs/workbench-ticker-evidence/before-ingest-ocr.png`
- After screenshot: `docs/workbench-ticker-evidence/after-ingest-ocr.png`
- 15-second ticker run clip: `docs/workbench-ticker-evidence/ticker-run.webm`
