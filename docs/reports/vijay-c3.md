# Milestone C3 Report — Live Pipeline Views

**Branch:** `feat/ui-main`  
**Status:** Implemented and unit-tested.

## Live View Decision (No Fifth View Built)

Per `docs/reports/vijay-ui-inventory.md`, I read all four existing live views (`LivePipeline.tsx`, `LiveMap.tsx`, `LiveWorkbench.tsx`, `LiveExecutionTree.tsx`) plus `LiveLogsDrawer.tsx`, `EdgeHoverTooltip.tsx`, `useRunEvents.ts`, `agentRegistry.ts`, and `Space.tsx`.
- `LivePipeline.tsx` stays the main live container (still exporting `NODES`, `nodeState`, `particlesFor`).
- `LiveMap.tsx` evolved onto the dark ink canvas with node kinds, traveling packets, 2s glow cap (<=2 nodes), and escalation markers.
- `LiveWorkbench.tsx` evolved to host the reusable `QuoteLift` signature moment in `ExtractorWorkbench` and an honest quiet-backend state.
- `LiveExecutionTree.tsx` remains the post-run DAG view.
- `LiveLogsDrawer.tsx` remains the accessible parallel log; under `prefers-reduced-motion` an inline `role="log"` panel surfaces directly inside `LivePipeline.tsx`.
- `SpaceContext.tsx` WebGL deferral was left untouched.

## What Changed

- `web/src/lib/agentRegistry.ts`: Cleaned display role labels (`Source · Document`, `Extractor`, `Verifier`, `Grounding · Comparator`, `Advocate`, `Challenger`, `Adjudicator`, `Applicability · Diff`, `Gap Analyst`, `Change intents`). No model, provider, or library names.
- `web/src/scenes/LiveMap.tsx`: Dark ink surface with 2% grain, `SOURCE` / `GATE` / `AGENT` tags, traveling `#EBDBBC` packets on active edges, 2s breathing glow capped at 2 nodes, action-colour flash + escalation indicator on failed gates, `NOT_REPORTED` for skipped/unstarted stages, and explicit quiet-backend status when no events exist.
- `web/src/scenes/LiveWorkbench.tsx`: Replaced static quote highlight with shared `QuoteLift` component; quiet-backend message explicitly notes no timers run.
- `web/src/scenes/LivePipeline.tsx`: Added inline accessible `role="log"` section when `prefers-reduced-motion` is enabled.
- `web/tests/liveViews.test.tsx`: Tests quiet backend state, <=2 breathing glow cap, traveling packet rendering, and failed-gate escalation indicator.

## Verified

Ran in `web/`:
- `npm run typecheck` → passed
- `npm run lint` → passed (0 warnings)
- `npm run test -- --run` → **6/6 files, 35/35 tests passed**
- `npm run build` → passed in 31.22s

## Not Verified Yet

- End-to-end visual inspection against a live SSE stream has **not been run** in this environment; unit tests cover component rendering and state rules.
- `LiveExecutionTree.tsx` post-run ELK layout logic was kept intact without rewriting graph algorithms.
