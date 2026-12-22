# Workbench Data Availability Audit (Step 0)

Audit of what real data is available **during** an active run (via SSE `/api/runs/{run_id}/events` and read endpoints) versus **only after** `status == "succeeded"` (where endpoints return `409 not_ready` until `artifact.json` is written).

---

## 1. Read Endpoints During a Run

| Endpoint | Available during run? | Notes |
|---|---|---|
| `GET /api/runs/{run_id}/events` (SSE) | **Yes** | Streams `UiEvent`s live from start. |
| `GET /api/studio/runs/{run_id}/pages/{page}/image` | **Yes** | Renders directly from `RunPaths(run_id).upload` PDF as soon as run exists. |
| `GET /api/studio/runs/{run_id}/pages` | **Partial** | Returns `ready: false` while `_compute_pages` runs, then `PageRow[]` (`bucket`, `char_count`, `reason`, `ocr_regions`, `signals`). |
| `GET /api/studio/runs/{run_id}/pages/{page}` | **Partial** | `fragment_list` and `clause_spans` read from `artifact.json` (empty until `artifact.json` exists); `ocr_regions` and `signals` available once `_compute_pages` finishes. |
| `GET /api/runs/{run_id}/audit` | **Yes** | Reads `audit.db` directly (grows during run). |
| `GET /api/studio/runs/{run_id}/obligations` | **No** (`409 not_ready`) | Requires `job["status"] == "succeeded"`. |
| `GET /api/runs/{run_id}/requirements` | **No** (`409 not_ready`) | Requires `job["status"] == "succeeded"`. |
| `GET /api/runs/{run_id}/comparisons` | **No** (`409 not_ready`) | Requires `job["status"] == "succeeded"`. |
| `GET /api/runs/{run_id}/changes` | **No** (`409 not_ready`) | Requires `job["status"] == "succeeded"`. |

---

## 2. Per-Agent Live Availability Matrix

| Agent / Data item | Available DURING run? | Source | Unavailable until end (fallback) |
|---|---|---|---|
| **Track A ingest**: page number & page image | **Yes** | `page_reading` / `page_read` / `page_routed` + `/pages/{p}/image` | — |
| **Track A ingest**: route, char_count, reason, OCR regions | **Once pages ready** | `/studio/runs/{id}/pages` + `page_routed` (`detail.route`) + `page_ocr_checked` (`detail.confidence`, `gate_passed`) | Fragment bboxes (`fragment_list` only after `artifact.json`) — show page image + OCR regions + route/conf chips without fragment boxes |
| **Clause segmentation**: clause count | **Yes** | `clauses_found` (`detail.clauses`) | Full clause text & `char_start`/`char_end` spans (only in `artifact.json` after run) |
| **a1 Extractor**: quotes & pass/fail | **Yes** | `quote_checked` (`reader="first"`, `clause`, `detail.quote`, `detail.found`), `first_reader_done` (`detail.count`, `detail.set_aside`) | Full clause text & structured `action`/`subject`/`threshold` fields — show `clause` label + extracted `quote` text + grounded badge |
| **a2 Blind Verifier**: independent quotes & count | **Yes** | `quote_checked` (`reader="second"`, `clause`, `detail.quote`, `detail.found`), `second_reader_done` (`detail.count`) | Full clause text — show frosted `"a1 output hidden"` veil + a2's own extracted quotes |
| **C1 grounding**: pass/fail per quote | **Yes** | `quote_checked` (`clause`, `detail.quote`, `detail.found`, `detail.reader`) | — |
| **C2 double-read**: match/status per obligation | **Yes** | `numbers_checked` (`clause`, `detail.match`, `detail.status`, `message`) | Individual `read A` / `read B` numeric strings (only in audit/artifact after run) — show `match` + `status` + `message` |
| **C3 comparator**: agreement counts & conflicts | **Yes** | `readers_compared` (`agree`, `agreed`, `first_count`, `second_count`, `conflicts`) | Per-obligation `a1` vs `a2` field diffs (`obligations` endpoint is `409` while running) — show paired `a1` vs `a2` quotes from `quote_checked` + agreement counts |
| **a3 / a4**: argument summaries | **Yes** | `debate_requested` (`clause`), `advocate_done` (`clause`, `detail.argument`), `challenger_done` (`clause`, `detail.argument`) | — |
| **a5 Adjudicator**: ruling, confidence, reasoning | **Yes** | `ruling` (`clause`, `detail.ruling`, `detail.confidence`, `detail.reasoning`) | — |
| **mid Gap Analyst**: flagged clauses count | **Yes** | `coverage_checked` (`detail.flagged`, `detail.total_clauses`, `detail.clauses`) | Full uncovered clause text — show clause list + flagged count |
| **Comparison engine (C4·C5)**: per-pair status & drift | **Yes** | `compared` (`clause`, `detail.pairs`, `detail.drift`), `rule_matched` (`matched`, `rule_id`), `conflict_check` (`conflicts`) | Detailed field diff rows (`threshold_differs`, `left → right` in `/comparisons` after run) — show 3 doc cards + live pair status & drift count |
| **Change intents**: count, types, clause ref | **Yes** | `change_drafted` (`clause`, `detail.count`, `detail.types`), `changes_listed` | Full `current_state_raw` / `required_state_raw` / `evidence_quote` (`/changes` after run) — show stacked intent cards with `ref`, `types`, `count`, `human_review_required=true` |

---

## 3. Replay Mode (`Replay 4×`)
During `Replay 4×` on an already-completed run (`status == "succeeded"`), `/pages`, `/obligations`, `/comparisons`, and `/changes` **are** available, so the Workbench can enrich highlights with full clause text and diff rows when present while gracefully falling back to event-only data during a live run.
