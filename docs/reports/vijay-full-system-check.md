# Full System Check — Vijay's Laptop

**Date:** 2026-12-24 (IST)  
**Base commit:** `76f4dec` (`origin/main`)  
**Machine:** Windows (`make.exe` via WinGet, `.venv` Python 3.11, Node/npm, Playwright)  
**Scope:** Report only. No code fixes made.

---

## Summary Table

| Step | Command / Action | Status |
|---|---|---|
| Step 1a | `make install` | **WORKED** |
| Step 1b | `make test` (`test-api` + `test-web`) | **WORKED** |
| Step 2 | `make dev` + click through screens on `http://localhost:5173` | **WORKED** (with noted gaps below) |
| Step 3 | `make docker-up` | **NOT RUN** (no Docker daemon available) |

---

## Step 1 — `make install` & `make test`

### `make install` — **WORKED** (exit code 0, 3m12s)
- `.venv/Scripts/python.exe -m pip install -e ".[dev,ocr,api]"`: finished cleanly (`Successfully installed jatayu-uc2-0.1.0`).
  - **Note (not fixed):** `Makefile:16` omits the `ocria` extra (same gap fixed in `docker/api.Dockerfile` at `76f4dec`). It succeeded here because `liteparse` was already installed in this `.venv` previously.
- `cd web && npm ci`: added 656 packages (`npm audit` reported 34 vulnerabilities: 2 low, 11 moderate, 18 high, 3 critical).
- `cd web && npx playwright install chromium firefox`: downloaded Playwright Firefox 132.0 (build `v1466`) alongside existing Chromium.

### `make test` — **WORKED**
Run separately via `make test-api` and `make test-web`:

- **`make test-api`** (`.venv/Scripts/python.exe -m pytest tests/test_api -q`, 1m38s, exit code 0):
  - **63 total — 62 passed, 0 failed, 1 skipped**
  - (The 1 skip is the guard test `the rule store now has the rollout operations` in `tests/test_api/test_lifecycle_api.py`.)
- **`make test-web`** (`cd web && npm test` → `vitest run`, 9.74s, exit code 0):
  - **11/11 test files — 49 passed, 0 failed, 0 skipped**

---

## Step 2 — `make dev` & Screen Audit on `http://localhost:5173`

### Server startup — **WORKED**
- Running `make dev` directly under Windows `make.exe` started **both** processes:
  - Vite dev server on `http://localhost:5173` (`VITE v5.4.11 ready in 763 ms`).
  - FastAPI + worker supervisor on `http://127.0.0.1:8000` (took a few extra seconds to finish importing; after startup, `GET http://localhost:5173/api/health` returned `200` `{"ok":true,"storage_writable":true,"worker_supervisor_alive":true,"queued":0,"running":0}`).
- **Data note:** `storage/api` had no `users.json` (no local account created). To sign in and inspect authenticated screens without inventing credentials, the API process was restarted with `API_DATA_DIR=storage/e2e-api` (same Vite process on `5173`), using the seeded E2E analyst account (`analyst@e2e.test`).

### Screens visually inspected (Chromium, 1440×900, Playwright)
- **Blank screens:** None (0/8).
- **Page errors (`pageerror`):** None (0).
- **HTTP errors (`status >= 400`):** None (0).
- **Console errors/warnings:** 1 React dev warning on `/` (`CommandCenter`): `KpiButton` inside `SlotClone` missing `React.forwardRef()` (`web/src/scenes/CommandCenter.tsx:89`).

| Screen | URL | Result | Observed Notes |
|---|---|---|---|
| Sign in | `/signin` | **WORKED** | Clean form (`GSI`, email, password, `Sign in` button). Signing in redirected cleanly to `/`. |
| Command Center | `/` | **WORKED** | Dark top bar, KPI tiles, `C6 AUDIT`, `COMPARISONS · C5`, waterfall, donut, route per page all rendered. 1 React `forwardRef` console warning noted above. |
| Run review | `/runs/r-00000000000000d1` | **WORKED** | `rbi_msme_amendment_2026.pdf`, `Succeeded`, `104 events · chain ok`, all 5 tabs (`Obligations 6`, `Comparisons 3`, `Change intents 2`, `Gaps 0`, `Audit 104`) visible. |
| Obligations tab | `/runs/r-00000000000000d1?tab=obligations` | **WORKED** | 6 obligation cards with `C1 grounded` / `C2 agree` / `C4 applies` checks and right-side detail panel (`Risk score 100%`). |
| Users | `/users` | **WORKED** (known empty state) | Renders `Users Page` heading, `DemoRolloutStrip` (`0 users`, `Rollout monitor: unknown`), and the expected empty-state message: `No borrower accounts are seeded yet. Run the demo seed or check /api/demo/users.` Due to the known `GET /api/demo/users` (snake_case array) vs `UsersPage.tsx` (camelCase object) contract mismatch — not fixed here. |
| Admin | `/admin` | **WORKED** | Renders `Admin Authorisation`, `0 pending`, `Roll back` hold button. Note: unavailable reasons still display stale text `"not yet merged onto main"` for `src/rollout/` and `src/issues/` (the packages are merged; the 4 summary getter functions are simply not exposed). `StageTrack` also shows `5%` highlighted in `--yellow` (`#EBDBBC`) while rollout data is unavailable. |
| Dashboard | `/dashboard` | **WORKED** | Renders `RULE-MSE-COLLATERAL-01`, `StageTrack`, `ThreeWayCompare` (`not reported by backend`), pending updates `0`, Gate 2 / Open Issues showing `not available` (same stale `"not yet merged onto main"` wording). |
| Design system | `/design` | **WORKED** | Renders `Instrument specification`, core palette swatches, dark ink scale, and status pairs section. |

*(Playwright note: `waitUntil: 'networkidle'` timed out on `/users` because `DemoRolloutStrip` holds open an SSE stream to `/api/admin/events`; switching the audit script to `domcontentloaded` completed all 8 screens in 21s.)*

---

## Step 3 — `make docker-up`

- **Status:** **NOT RUN**
- **Reason:** No Docker daemon is available on this machine. `docker info --format '{{.ServerVersion}}'` failed with:
  ```text
  failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine; check if the path is correct and if the daemon is running: open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.
  ```
- Docker was not installed per instructions.

---

## Notable Gaps Found (Not Fixed Here)

1. **`Makefile:16`** installs `.[dev,ocr,api]` without `ocria` (same omission fixed in `docker/api.Dockerfile` at `76f4dec`).
2. **`/users` contract mismatch** (known): `GET /api/demo/users` returns a snake_case JSON array; `UsersPage.tsx` expects a camelCase object (`{ users: [...] }`).
3. **Stale `"not yet merged onto main"` copy** on `/admin` and `/dashboard` unavailable sections (`src/rollout/`, `src/gate2/`, `src/issues/` are merged; only the 4 summary getters expected by `src/api/admin.py` do not exist yet).
4. **`StageTrack` highlights `5%`** in `--yellow` on `/admin` and `/dashboard` even when rollout data is `not available`.
5. **React `forwardRef` console warning** from `KpiButton` in `web/src/scenes/CommandCenter.tsx:89`.
6. **Container build / `import liteparse` inside Docker:** not run (no Docker daemon).
