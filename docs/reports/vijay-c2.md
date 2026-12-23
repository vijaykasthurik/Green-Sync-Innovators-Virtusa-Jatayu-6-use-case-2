# Milestone C2 Report — Intro Sequence & Reusable QuoteLift

**Branch:** `feat/ui-main`  
**Status:** Implemented and unit-tested.

## What Changed

- **`web/src/ui/QuoteLift.tsx`**: Reusable GPU-composited (`opacity` and `transform` only) component that highlights a verbatim quote inside a circular snippet and lifts it onto an obligation card with a 2px yellow rule and source line. Shared between Milestone C2 (intro step 2) and Milestone C3 (Extractor signature moment).
- **`web/src/scenes/IntroOverlay.tsx`**: Six-beat (~7.6s) intro on the `--ink-900` dark canvas with subtle 2% grain (`.dark-grain`):
  1. `VINCARA OS` wordmark, then `"Circular in. Verified rule out."` 400ms later.
  2. Circular page appears and `QuoteLift` lifts the sentence into an obligation card.
  3. Three columns (`CIRCULAR` / `POLICY` / `LIVE RULE`) form with the right-hand drift gutter reading `Differs`.
  4. Human authorisation lands and resolves the view into one verified rule statement.
  5. Dismisses to reveal the workspace underneath.
  - Visible `Skip` button and `Esc` key both dismiss immediately.
  - First-run flag stored in `localStorage` wrapped in `try/catch` (`?intro=1` replays for demos).
  - Honours `prefers-reduced-motion`: jumps straight to the final static frame with no auto-advance or motion.
  - Zero audio, zero model/provider/library names.
- **`web/src/App.tsx`**: Mounted `IntroOverlay` inside `SpaceProvider`.
- **`web/tests/intro.test.tsx`**: Covers `QuoteLift`, `Skip` button + persistence, `Esc` dismissal, and `localStorage` throwing errors safely.

## Verified

Ran in `web/`:
- `npm run typecheck` → passed
- `npm run lint` → passed (0 warnings)
- `npm run test -- --run` → **5/5 files, 33/33 tests passed**
- `npm run build` → passed in 28.12s

## Not Verified Yet

- Manual 60fps profiling on integrated graphics hardware has **not been run** in this environment; implementation strictly uses `opacity` and `transform` only (no width/height/top/left animation).
