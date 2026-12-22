# Live Workbench Report

## Summary of Changes

Phase A (the active run state) of the Live Analysis page (`web/src/scenes/LivePipeline.tsx`) has been replaced with a 36% / 64% split-screen **Live Map + Live Workbench**:

- **Left (36%): `web/src/scenes/LiveMap.tsx`**
  - Compact read-only pipeline graph showing nodes in execution order (`ingest`, `a1`, `a2`, `C3`, `a3`, `a4`, `a5`, `compare`, `mid`, `intents`).
  - Active node ring, green completed state, flowing edge dot between completed and running nodes, and click-to-open agent logs.
  - Excludes `C6` (remains in the run header badge).
- **Right (64%): `web/src/scenes/LiveWorkbench.tsx`**
  - 56 px top strip with slot badge, role name, status chip, live ticking timer (`fmtClock`), and human-readable location (`humanLocation`, keeping raw ids like `UPLOAD-8a7eef59::...` only in tooltips and logs).
  - Per-agent visualizers: `IngestWorkbench`, `ExtractorWorkbench` (including `a1 output hidden · blind verification` veil for `a2`), `ComparatorWorkbench`, `DebateWorkbench`, `CompareWorkbench`, `IntentsWorkbench`, and `GapWorkbench`.
  - Compact bottom-aligned 5-line log ticker (`CompactTicker`) with no blank space above it, plus `View logs` button.
- **Data availability audit**: `docs/workbench-data.md`.

## Bug Fixes

1. **Timer stuck at `00:00`**: Updated the `now` interval `useEffect` in `web/src/scenes/LivePipeline.tsx` so it ticks during both live runs and `replaying` (`Replay 4×`), freezing on completion.
2. **Empty space above log ticker**: `CompactTicker` is `shrink-0` and bottom-aligned directly beneath the `flex-1` Workbench body.
3. **Raw ids in visible text**: `humanLocation()` strips `UPLOAD-<hash>::` prefixes and formats hyphenated/underscored slugs into readable labels (e.g. `Clause 3(d)`, `Annex summary of changes`), preserving the raw id in the `title` tooltip.

## Verification

- **Static checks & unit tests** (`ui-studio/web`):
  - `npm run typecheck`: passed
  - `npm run lint`: passed (`--max-warnings 0`)
  - `npm test -- --run`: 2 test files, 19 tests passed (`tests/runState.test.ts`, `tests/studio.test.tsx`)
  - `npm run build`: succeeded
- **Playwright E2E** (`ui-studio/e2e`):
  - `npx playwright test --config=../e2e/playwright.config.ts ../e2e/live-analysis-tree.spec.ts ../e2e/studio.spec.ts --project=chromium`: **15 passed**
- **Untouched files**:
  - `web/src/scenes/LiveExecutionTree.tsx`: 0 changes (`git diff --stat` verified).
  - Backend `src/` and other scenes (`NewAnalysis.tsx`, `CommandCenter.tsx`, `RunReview.tsx`, `PageInspector.tsx`): untouched by this work order.

## Evidence

- `docs/live-workbench-evidence/stage-01-ingest.png`
- `docs/live-workbench-evidence/stage-02-a1.png`
- `docs/live-workbench-evidence/stage-03-a2.png`
- `docs/live-workbench-evidence/final-tree.png`
- `docs/live-workbench-evidence/workbench-replay.webm`
