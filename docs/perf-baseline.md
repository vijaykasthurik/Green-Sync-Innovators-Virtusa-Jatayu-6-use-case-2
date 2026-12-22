# Perf baseline — UI ↔ backend fetching (before any fix)

Branch `perf/fetch`, base commit `3305c41` (snapshot of the UI in use) + measuring harness only.
Machine: the development laptop (Windows 11, local disk), production build served by the API
(`vite build` → `web/dist`), Chromium (Playwright, headless, 1440×900), API on `127.0.0.1`.
Measured 2026-12-22. All numbers are medians of 3 measured page views (after 1 unmeasured
warm-up view for the "repeat visit" tables).

## How it was measured

| Tool | What it records |
|---|---|
| `src/api/perftrace.py` (`PERF_TRACE=1`, off by default) | per API request: path, status, total ms, bytes sent, ms in file reads/JSON parsing (`io`), hash-chain verification (`audit`), response validation + serialisation (`ser`) → `<data_dir>/perf_trace.jsonl` |
| `scripts/perf/measure_ui.mjs` | per page view: every request (url, start, ms, bytes, repeats), first meaningful content, fully loaded, React commit count (DevTools-hook stub, works on the production build); `PERF_COLD=1` = new browser context per view (empty cache = first visit) |
| `scripts/perf/measure_live.mjs` | live run: per SSE event, backend write time → browser arrival → first React commit after it; checks every event arrives once, in order, identical to `events.jsonl` |
| `scripts/perf/golden.py` + `tests/perf/test_golden.py` | golden JSON of every read endpoint; deep-equality compare (order included) |
| `scripts/perf/tables.py` | the tables below |

Definitions: **first** = first frame where `<main>` shows ≥ 40 chars of real text (no route-level
loading placeholder). **full** = all non-stream requests done, no skeleton left in `<main>`, page
image decoded (inspector). **boot** = navigation → first API request (HTML + JS load/parse/run).
**data** = first API request → last data response. **render** = last data response → fully loaded.

Runs measured (all real analyses through the API; inputs built by `scripts/perf/make_inputs.py`):

| Label | File | Pages | Run | Analysis time |
|---|---|---|---|---|
| 3p | `synthetic_rbi_msme_amendment_3p.pdf` (2 native + 1 scanned page) | 3 | `r-5b3dc5d98d6d281b` | 93 s |
| 3p_ocr | same 3 pages rasterised at 200 dpi (every page OCR) | 3 | `r-bfb1740d8ebfd8b8` | 687 s |
| 65p | first 65 pages of `rbi_prepayment_charges.pdf` (no 65-page circular exists here), 490 clauses | 65 | `r-da24202bf6c31bf5` | *pending — see §6* |
| live 3p | `perf_3p.pdf`, run while measuring | 3 | `r-7cb9201b209775a1` (separate data dir) | — |

## 1. Page loads — first visit (empty browser cache), production build, `127.0.0.1`

#### 3p
| Page | first | full | boot | data | render | req | api | dup | slowest API (browser / server ms) | commits |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| Command Center | 223 | 294 | 115 | 164 | 15 | 22 | 7 | 0 | `/api/runs/{id}` 108 / 30 | 20 |
| Live analysis (replay) | 459 | 555 | 120 | 424 | 0 | 30 | 10 | `/api/runs/{id}`×2, `/api/runs?page_size=50`×2, `/api/runs?page_size=100`×2 | `/api/runs` 167 / 63 | 28 |
| Review: obligations | 253 | 321 | 117 | 194 | 0 | 27 | 10 | 0 | `/api/runs/{id}/audit` 144 / 100 | 24 |
| Review: comparisons | 242 | 313 | 115 | 197 | 0 | 26 | 9 | 0 | `/api/runs/{id}/audit` 143 / 100 | 23 |
| Review: changes | 244 | 319 | 121 | 199 | 0 | 25 | 8 | 0 | `/api/runs/{id}/audit` 142 / 100 | 15 |
| Review: gaps | 240 | 323 | 122 | 201 | 0 | 25 | 8 | 0 | `/api/runs/{id}/audit` 146 / 100 | 15 |
| Review: audit | 258 | 358 | 125 | 254 | 45 | 25 | 8 | 0 | `/api/runs/{id}/audit` 199 / 100 | 15 |
| Page inspector p1 | 187 | 344 | 129 | 207 | 7 | 30 | 13 | 0 | `/api/runs/{id}/audit` 149 / 100 | 21 |
| Page inspector p3 | 174 | 340 | 115 | 208 | 10 | 30 | 13 | 0 | `/api/runs/{id}/audit` 151 / 100 | 21 |

Inspector in-app page switch (click → page image decoded): to page 2: **461 ms**, back to page 1: **466 ms**.

#### 3p_ocr
| Page | first | full | boot | data | render | req | api | dup | slowest API (browser / server ms) | commits |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|
| Command Center | 215 | 310 | 121 | 172 | 26 | 22 | 7 | 0 | `/api/runs` 99 / 63 | 20 |
| Live analysis (replay) | 489 | 577 | 117 | 429 | 0 | 30 | 10 | `/api/runs/{id}`×2, `/api/runs?page_size=50`×2, `/api/runs?page_size=100`×2 | `/api/runs` 158 / 63 | 28 |
| Review: obligations | 246 | 307 | 115 | 176 | 7 | 27 | 10 | 0 | `/api/runs/{id}/audit` 118 / 100 | 22 |
| Review: comparisons | 260 | 316 | 121 | 180 | 4 | 26 | 9 | 0 | `/api/runs/{id}/audit` 125 / 100 | 22 |
| Review: changes | 244 | 302 | 120 | 172 | 0 | 25 | 8 | 0 | `/api/runs/{id}/audit` 114 / 100 | 15 |
| Review: gaps | 234 | 289 | 121 | 166 | 4 | 25 | 8 | 0 | `/api/runs/{id}/audit` 114 / 100 | 14 |
| Review: audit | 235 | 318 | 123 | 169 | 32 | 25 | 8 | 0 | `/api/runs` 125 / 63 | 15 |
| Page inspector p1 | 181 | 322 | 119 | 191 | 7 | 30 | 13 | 0 | `/api/runs/{id}/audit` 124 / 100 | 21 |
| Page inspector p3 | 186 | 339 | 127 | 204 | 4 | 30 | 13 | 0 | `/api/runs/{id}/audit` 134 / 100 | 21 |

Inspector page switch: to page 2: **461 ms**, to page 1: **463 ms**.

Repeat visits (assets cached) are 129–293 ms fully loaded; the full tables are in
`docs/perf-evidence/baseline-ui.json`. One repeat-visit inspector switch to a never-seen page
took **1,576 ms** (first click also loads and starts the 3D background, see M1).

## 2. The same pages through `http://localhost` and through the Vite dev server (3p, first visit)

| Page | `127.0.0.1` build | `localhost` build | `127.0.0.1` dev server |
|---|---:|---:|---:|
| Command Center | 294 | **644** | **5,482** (first load: dependency pre-bundling), then ~350 |
| Review: obligations | 321 | 664 | 434 |
| Page inspector p1 | 344 | 660 | 386 |
| boot (navigation → first API call) | 115–129 | **415–429** | 138–144 (63 requests/page, unbundled) |

## 3. Server time per endpoint (PERF_TRACE, during the page loads above; ~8 parallel requests)

| Endpoint | n | p50 ms | max ms | io | audit | ser | bytes sent |
|---|---:|---:|---:|---:|---:|---:|---:|
| `/api/studio/runs/{id}/pages/{n}/image` | 12 | 105.5 | 452.4 | 0.5 | 0 | 0 | 77,733 |
| `/api/runs/{id}/audit` | 58 | **100.4** | 225.6 | 6.6 | **51.0** | 1.4 | 5,842 |
| `/api/runs` (list) | 164 | 63.5 | 112.5 | 16.1 | 0 | 3.9 | 1,373 |
| `/api/studio/runs/{id}/metrics` | 31 | 47.2 | 91.9 | 8.4 | 0 | 3.5 | 1,346 |
| `/api/studio/runs/{id}/pages` | 34 | 42.3 | 76.9 | 5.0 | 0 | 6.1 | 414 |
| `/api/studio/runs/{id}/obligations` | 74 | 39.9 | 75.6 | 4.5 | 0 | 3.3 | 7,407 |
| `/api/studio/trend` | 8 | 38.6 | 52.0 | 12.1 | 0 | 6.3 | 638 |
| `/api/studio/runs/{id}/pages/{n}` | 20 | 33.2 | 1,043.6 | 3.7 | 0 | 1.1 | 1,764 |
| `/api/studio/runs/{id}/events` | 8 | 31.1 | 55.1 | 0.7 | 0 | 9.2 | 9,179 |
| `/api/runs/{id}/requirements` | 40 | 31.1 | 61.0 | 2.6 | 0 | 2.9 | 1,240 |
| `/api/runs/{id}` | 82 | 30.1 | 76.7 | 4.4 | 0 | 2.8 | 931 |
| `/api/runs/{id}/changes` | 40 | 30.0 | 62.5 | 2.0 | 0 | 3.8 | 1,034 |
| `/api/auth/session` | 74 | 2.5 | 5.7 | 0 | 0 | 0.5 | 136 |

The same endpoints one at a time (curl, 5 calls each): 4–35 ms. The higher medians above are
queueing: one Python process serves ~8 parallel requests per page. The `max` values are first
computations (page image render, page diagnostics) that are then cached on disk.

## 4. Live run (3p, `r-7cb9201b209775a1`)

| | p50 | p95 | max |
|---|---:|---:|---:|
| backend writes event → browser receives it | 518 ms | 887 ms | — |
| browser receives → first React commit | 84 ms | 132 ms | — |
| **backend writes → visible** | **601 ms** | **958 ms** | 1,226 ms |

Delivery: 245 of 245 events, in order, identical to `events.jsonl`.

## 5. Findings — (M) our mistake vs (P) pipeline work

| # | Finding | Class | Evidence |
|---|---|---|---|
| M1 | **Inspector page switch remounts the whole scene.** The scene key is the URL path, so `/pages/1 → /pages/2` plays the 0.4 s scene exit + entry animation; the new page's data request starts only after it. | (M) | switch 461–466 ms while the requests take 8 + 5 ms; request trace: click at 0 ms, `/pages/2` requested at 522 ms (first click also loads three.js: 250 ms) |
| M2 | **`localhost` costs ~300 ms per first visit.** The API listens on IPv4 `127.0.0.1` only; Windows Chromium tries IPv6 `::1` first. | (M) | boot 115–129 ms → 415–429 ms; full 294 → 644 ms |
| M3 | **Live analysis of a finished run downloads its events twice and refetches.** The live stream opens before the run's status is known; once the status says "finished" the stream is dropped and the history is fetched again; the replay's end then invalidates run, run list and metrics. | (M) | `/api/runs/{id}`×2, both run lists ×2, metrics ×2; data phase 424 ms vs 164–201 ms on other pages |
| M4 | **The run list is fetched twice on every page** (`page_size=50` for the run switcher, `page_size=100` for Command Center / palette) for the same data. | (M) | both requests on every page; 63 ms server each, competing with the page's own data |
| M5 | **Audit is recomputed on every request**, including for finished runs: full C6 chain verification, `user_actions.jsonl` chain verification, re-read + re-normalise of every audit event. Every Review and Inspector view requests it. | (M) | slowest request on 7 of 9 pages; 100 ms server p50, 51 ms of it chain verification |
| M6 | **Waterfall on Review / Inspector**: obligations, requirements, changes, page data wait for the run summary before starting. | (M) | cold Review: run summary 141 → 235 ms, then the 5 data requests start at 240 ms |
| M7 | **Live events reach the screen 0.6–1 s after they are written**: supervisor picks up audit rows every 0.5 s, the SSE loop checks the file every 0.4 s, the browser batches renders every 120 ms. | (M) | §4 |
| P1 | Analysis time itself (93 s / 687 s; OCR ~10 s per scanned page) | (P) | left alone |
| P2 | First render of a page image / page diagnostics (one-off, then cached on disk) | (P)/(M) borderline — already cached | 452 ms / 1,044 ms max, ~5 ms after |
| P3 | 65-page run: first attempt was ended by the adapter's 90 s heartbeat limit after the worker's heartbeat thread was starved for 258 s while the first reader processed 490 clauses (pipeline holding the GIL). Re-run with `API_HEARTBEAT_TIMEOUT_SECONDS=3600` (setting only). Not a fetching issue; reported, not changed. | (P) + config | `r-983baaf24d9d3468` job error "no heartbeat for 258 s" |

Not findings: page images are already cached on disk and sent with `Cache-Control: private,
max-age=3600`; responses are already gzip-compressed (`GZipMiddleware`, min 1 KB; SSE excluded);
artifact JSON is already parsed once per file version.

Targets vs baseline (3p, first visit): Review < 800 / 1,500 ms ✓ (≈ 250 / 320 ms);
Command Center < 1 s ✓; inspector switch < 300 ms ✗ (461 ms); no URL fetched twice ✗ (Live);
live event visible < 300 ms ✗ (p50 601 ms). The 65-page run (§6) decides the rest.

## 6. 65-page run

Pending: the analysis was still running when this baseline was committed. It will be measured
with the code at this commit (separate checkout), and added here before any fix is evaluated.
