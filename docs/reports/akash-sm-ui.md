# UI & Responsive Audit — Akash S M (`feat/rollout-e2e-and-ui`)

## Real Visual Screenshots Captured & Inspected
Captured 16 real Playwright Chromium screenshots under `docs/reports/screenshots/` across **4 viewports**: `768×1024` (below 1024), `1024×768`, `1280×800`, and `1440×900` for `/`, `/admin`, `/users`, and `/runs/r-00000000000000d1`.

| Screenshot | Viewport | Visually checked? | Finding |
|---|---|---|---|
| `admin-768.png` | `768×1024` | **Yes** | Clean single-column layout, zero overlap, wordmark legible, blocking-gate reason visibly rendered below `StageTrack`. |
| `command-center-1024.png` | `1024×768` | **Yes** | **Wordmark overlap fixed** (`Shell.tsx` hiding `PageTitle`/divider below `xl`). Crisp ivory `#FAFAF7`, Cabinet Grotesk / Switzer / JetBrains Mono. Note: `C6 AUDIT · INDEPENDENCE` chip truncates `"chain verified · ..."` slightly at `1024px`, and honestly displays `a1_a2_same_family = true` / `a3_a4_same_family = true`. |
| `admin-1280.png` | `1280×800` | **Yes** | Clean three-band layout, generous whitespace, active `5%` stage highlighted, blocking-gate reason clearly visible below `StageTrack`. |
| `users-1440.png` | `1440×900` | **Yes** | Clean 5-column cohort view with verbatim quote card on `Asha Menon` and honest `NO DECISION AVAILABLE` on the other 4 accounts. **Bug spotted by eye:** subtitle reads `"Stage 0% places 1 of 5 accounts in cohort."` even when the active rollout is at stage `5%`. |

## Fixes Applied on This Branch
1. **`web/src/ui/kit.tsx` (`StageTrack`):** Rendered the blocking gate reason visibly below the stage track (`Blocked by gate: ...`) instead of hiding it inside a hover-only tooltip. This immediately made `e2e/users-issues-rollout.spec.ts` pass end to end (`1 passed (27.5s)`).
2. **`e2e/seed_api_data.py`:** Seeded a real active rollout (`RULE-MSE-COLLATERAL-01` v8 at stage `5%`) via the real HTTP API (`draft -> backtest -> shadow -> 3-leg Gate 2 sign -> 200 mockbank decisions -> stage 5%`).

## Still Open (Honest List)
- `Users Page` subtitle (`users-1440.png`) still displays `"Stage 0%"` when an active rollout is at stage `5%` (spotted visually during this audit).
- `C6 AUDIT · INDEPENDENCE` status chip on Command Center slightly truncates `"chain verified · ..."` at `1024px`.
- Stages 10 (`Gate 2` signing), 11 (`Shadow` start), and 12 (`Backtest` run) remain API-only per **`docs/adr/0004-stages-10-12-api-demo-narration.md`**.
- `e2e/edge-hover-label.spec.ts:80:7` remained flaky at `1280×720` in the earlier baseline.
- Same model family across all agent slots in `config/models.toml` — flagged to Vijay for mentor Q&A.
