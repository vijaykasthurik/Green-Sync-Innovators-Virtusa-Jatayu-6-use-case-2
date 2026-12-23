# Milestone Report — E3: Rollout Status Strip (`feat/ui-reviewer`)

## What Was Built
- `web/src/components/RolloutStrip.tsx`
- Read-only strip displaying rule id, version, four-dot track (`5 / 25 / 50 / 100`), user count, and monitor dot.
- Subscribes over SSE to `GET /api/admin/events` (no polling).
- Monitor dot renders neutral (`bg-foam`) for `unknown` (never green), green (`bg-compliant-fg`) for `green`, red (`bg-action-fg`) for `red`, with hover `Tip` naming the monitor and state.
- Shows a dismissible rollback banner naming the restored version.

## Verified
- `npm.cmd run typecheck` → exit 0
- `npm.cmd run test -- --run` → `tests/rolloutStrip.test.tsx` passed (1/1)
- `npm.cmd run build` → exit 0

## Not Verified (and Why)
- Live SSE stream `GET /api/admin/events` was not verified (endpoint not yet on `main`, Python 3.11 not installed locally).
