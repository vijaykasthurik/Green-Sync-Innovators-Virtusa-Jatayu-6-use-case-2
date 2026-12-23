# UI Inventory — Akash S (`feat/ui-reviewer`)

- **Date:** 2026-12-23
- **Design system status:** **NOT landed yet.** `web/src/theme/palette.ts` still contains the Cobalt Glacier palette (`#FFFFFF`, `#0B1B3F`, `#2563EB`) rather than the ivory tokens (`#FAFAF7`, `#F0F0EB`, `#E5E4DF`, `#EBDBBC`, `#BFBFBA`), and there is no `/design` route.

## Reusable Kit (`web/src/ui/kit.tsx`)

- Constants: `NOT_REPORTED = 'not reported by backend'`, `pct`
- Types: `Status = 'ok' | 'bad' | 'warn' | 'idle' | 'info' | 'live'`
- Surfaces & typography: `Glass`, `Solid`, `Label`, `Mono`, `Kbd`, `Rise`
- Data & status: `Chip`, `Roll`, `Metric`, `Tip`
- Actions: `Btn` (`primary | grad | solid | ghost | danger`)
- States: `Empty`, `Failure`, `Skel`
- Branding: `GsiWordmark`

## Existing API Layer (`web/src/api/`)

- `client.ts`: `api<T>(path, init)` (same-origin cookies, automatic `x-csrf-token` header on mutations, calm `ApiError` objects), `isApiError`, `csrfToken`.
- `useRunEvents.ts`: reference SSE subscription pattern using `EventSource` with `withCredentials: true`, throttled flush, and cleanup. I will follow this pattern for `GET /api/admin/events` in `RolloutStrip.tsx`.

## Existing Helpers (`web/src/lib/`)

- `agentRegistry.ts`: `AGENT_ORDER`, `AGENT_BY_SLOT`, `eventSlot`, `describeAgentEvent`, `agentProgress`, `buildAgentRecords`. Confirms agent role naming (Extractor, Blind Verifier, Advocate, Challenger, Adjudicator, Gap Analyst).
- `routes.ts`: `commandCenterUrl`, `newAnalysisUrl`, `liveUrl`, `reviewUrl`, `inspectorUrl`.

## Existing Scenes (`web/src/scenes/`)

13 existing scenes: `CommandCenter`, `CommandCenterDetail`, `EdgeHoverTooltip`, `LiveExecutionTree`, `LiveLogsDrawer`, `LiveMap`, `LivePipeline`, `LiveWorkbench`, `NewAnalysis`, `PageInspector`, `RunHeader`, `RunReview`, `SignIn` (+ `review/` tabs).

## Kit Additions Needed (Request for Vijay)

1. `EvidenceCard` — mono quote with 2px left yellow rule, source line beneath (`--t-xs`), and expand control if truncated.
2. Press-and-hold interaction (700ms clockwise accent arc, keyboard `Space` hold support) for critical issue reporting and rollback confirmation.
3. Ivory design tokens in `web/src/theme/palette.ts`, `web/src/styles.css`, and `web/tailwind.config.ts` (matching `ref/design_system.md`), including `--status-compliant-*`, `--status-pending-*`, `--status-assessing-*`, `--status-action-*`, and `--glow-action`.
