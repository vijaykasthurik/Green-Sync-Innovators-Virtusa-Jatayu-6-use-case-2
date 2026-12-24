# Studio UI — Stage 0 inventory

Branch `ui/studio` (worktree `../ui-studio`) from `ui/production` @ `102dbec`. That branch is the
integrated backend (`66e3302`) plus the existing `src/api/` adapter and `web/` app. The backend is
unchanged on both branches (proof: `git diff --stat 66e3302 -- src ':!src/api'` is empty).

All examples below are real values from the two recorded runs in
`tests/test_api/fixtures/recorded/{digital,scanned}/`. Those are
`rbi_msme_amendment_2026.pdf` (2 pages, born-digital) and `rbi_msme_amendment_2026_scanned.pdf`
(2 pages, image-only), recorded 2026-12-15.

> The work order names `synthetic_rbi_msme_amendment_2p.pdf` and a 65-page synthetic circular.
> Neither is in the workspace or the repository. A 65-page file was uploaded once through the old
> UI on 2026-12-15 and later deleted with the run history. The 2-page RBI MSME amendment
> (digital + scanned) above is the same document class and is used instead.

---

## 1. Metrics the backend already produces

Sources:
- **artifact** = `<run>/artifact.json`, returned by `scripts/run_pipeline.py::run_end_to_end`
- **store** = `<run>/backend/runs/<trace_id>.json` (`TrackBRunResult`, written by `RunStore`)
- **audit** = `<run>/backend/audit/<trace_id>.db` (C6)
- **events** = the API's normalised stream

### 1.1 Per run

| Field | Where | Example |
|---|---|---|
| `trace_id` | artifact | `run-20261215T111635Z` |
| `mode` | artifact | `live_hybrid` |
| `elapsed_ms` (Layers 3–6 only) | artifact | `143941.14` |
| `clause_count` | artifact | `8` |
| `disputed_count` | artifact | `6` |
| `c3_agree`, `c3_summary` | artifact | `false`, `"Partial verification: 0 agreed, 1 escalated"` |
| `conflicts_found`, `l3_disagreements_count`, `gate_blocks_count` | artifact | `0`, `6`, `0` |
| `blocked` | artifact | `false` |
| `audit_verified`, `audit_event_count` | artifact | `true`, `118` |
| `maker_checker_deltas.{verified_count, disputed_count, total_obligations_compared, obligation_agreement_rate, a1_a2_same_family, agreement_implies_independent_confirmation, caveat}` | artifact | `0, 6, 6, 0.0, true, false, "…"` |
| `a1_a2_same_family`, `a3_a4_same_family`, `independence_note` | artifact | `true`, `true`, `"… prompt-level separation only."` |
| `per_key_telemetry.<alias>.{calls, live_calls, cache_hits, http_429_retries, fallbacks, fallback_reasons, median_latency_ms, max_latency_ms}` | artifact | `service-a-1: 8, 8, 0, 0, 0, [], 7484.57, 17495.52` (alias shown to users as "Service A · key 1") |
| `http_429_count`, `http_429_by_key` | artifact | `0`, `{}` |
| `models.<slot>.{provider, configured, all_resolved, all_keys, used_fallback}` | artifact | hidden by default (`SHOW_MODEL_IDS`) |
| `coverage_report.{total_clauses, clauses_with_obligations, clauses_with_language_no_obligation, clauses_partial_coverage, flagged_clauses[]}` | artifact | `8, 4, 1, 0, [{clause_id, page, bbox, trigger_quote, matched_cues}]` |
| `escalations[].{kind, question, blocking, evidence}` | artifact | kinds `disagreement`, `unknown_data`, `ambiguous` |
| `rejected_quotes[]`, `quarantined_obligations[]`, `policy_quarantined_obligations[]` | artifact | `[]` in both runs |
| `used_fallback`, `ocr_backend` (OCR) | artifact | `false`, *(engine name hidden)* |

### 1.2 Per document

From `document_record`: `document_id, doc_type, circular_no, dept_code, dept_ref, title,
issue_date, issue_date_precision, issue_date_source_text, effective_date, pdf_sha256, page_count,
ocr_page_count, is_scanned_doc, failed_page_count, failed_pages, warnings, relation, relates_to,
ingested_at`.

Example: `RBI/2025-26/206`, `FIDD`, `2026-02-09` (`day`), effective `2026-04-01`, 2 pages,
2 OCR pages, scanned `true`.

### 1.3 Per page

| Field | Where | Example (scanned p1) |
|---|---|---|
| `char_count, text_coverage, image_coverage` | audit `TrackA measure` detail string only (`"chars=0 t_cov=0.000 i_cov=1.000"`) | `0, 0.000, 1.000` |
| Full `PageSignals` (`char_count, text_coverage, image_count, image_coverage, garble_ratio, alnum_ratio, thin_vector_count, native_table_count, rotation`) | **not persisted by a run.** Recomputed by the API with the backend's own `docintel.signals.measure(page)` on the run's uploaded PDF (read-only, deterministic) | `0, 0.0, 1, 1.0, 0.0, 0.0, 0, 0, 0` |
| Route bucket + `reason` | audit `TrackA route` detail (`"ocr_needed: image-only page"`); and `docintel.router.route()` | `ocr_needed`, `image-only page` |
| `ocr_regions` | `route()` → `PageDecision.ocr_regions` | `[(0, 0, 612, 792)]` |
| OCR region check: `mean_confidence, gate_passed, gate_failures, fell_back, quality_warnings, lexical_warnings, selection_reason` | audit `TrackA ocr_region_check` | `0.9841, true, [], false, [], [], primary_passed` |
| `ocr_pages[].{used_fallback, quality_warnings, gate_failures, selection_reason}` | artifact | `false, [], [], primary_passed` |
| Page size in pt | PDF (`page.rect`) | `612 × 792` |
| Per-page timing | audit timestamps of `measure / preprocess / ocr` events | p1 OCR prep 2.6 s |

### 1.4 Per clause

From artifact `clauses.<clause_id>`: `clause_id, heading_path, char_start, char_end, page_start,
page_end, text, min_confidence, has_ocr, requires_review, review_reasons, fragments[]`.

Fragment: `text, page, bbox [x0,y0,x1,y1] (pt), source native|ocr, confidence, ocr_engine
(hidden), block_index, warnings, low_confidence, lexical_doubt, lexical_checks, groundable`.

Example: `…::3-the-amendment-directions-modify-the::a`, chars 876–1184, page 1, min_conf 0.984.

### 1.5 Per obligation (finding)

From artifact `findings[]`:
- identity and text: `finding_id, obligation_id, clause_id, char_start, char_end, quote, action, subject, threshold{value,unit,comparator}, effective_date`
- service level: `sla_tier`
- location: `page, bbox, fragments[]`
- source and confidence: `source_kind, min_confidence`
- review: `verified_by, requires_review, can_auto_pass, decision_1, decision_2`
- scoring: `risk_score, is_drift`
- applicability: `applicability{value, reason, missing_fields, evaluated_with, requires_compliance_signoff}`
- second opinion: `a5_ruling, a5_confidence, debate{ruling, reasoning, advocate_argument, challenger_argument, confidence}`
- reader disagreement: `l3_dispute_detail{origin, a1_versions, a2_versions, field_conflicts[{field, a1_value, a2_value}], retry_history}`
- conflicts and gates: `conflicts, regulatory_conflicts, l3_disagreements, gate_blocks`
- rule match: `rule_resolution{matched, rule_id, matched_via, matched_tokens, reason}`
- comparisons: `diff{circular_vs_policy[], circular_vs_rule[], policy_vs_rule[], *_status}`
- changes: `change_intents[]`

Example: F-001, prohibit, ≤ ₹20,00,000, `risk_score 85`, `a5_ruling applies` at 0.99.

### 1.6 Per agent call

From store `llm_records[]`:
- call: `slot (a1…a5, mid), key_alias, configured_key_alias, attempt_number, http_status`
- timing and cost: `latency_ms, tokens, cached, cache_key`
- recovery: `http_429_retries, used_fallback, fallback_reason`
- `attempt_history[]`: each attempt's `{key_alias, http_status, latency_ms, http_429_retries, blocked_by_family_guard, error}`
- `model`, `provider` — hidden by default

Recorded corpus: 889 calls (a1 316, a2 97, a3/a4/a5 146 each, mid 38). `tokens` is non-zero on
324; it is 0 for cache hits and when the provider returned no usage. Example: a1, service-a-1,
200, 1333.55 ms.

### 1.7 Per check

| Check | Source | Fields | Example |
|---|---|---|---|
| C1 grounding | audit `C1 quote_grounding` | `agent, clause_id, char_offset, grounded, quote`; outcome `grounded/rejected` | a1, offset 4, grounded |
| C2 double read | audit `C2 number_double_read` (span = obligation) | `status, extracted, candidates, reason`; outcome `agree/disagree` | `[2000000.0,"inr","<="]`, agree |
| C3 compare | audit `C3 compare` | `a1_count, a2_count, agreed_count, matched_count, conflicts, only_in_a1, only_in_a2, attempt` | 2, 5, 0, 1, 1 |
| C3 coverage (gap finder) | audit `C3_coverage coverage_check` + artifact `coverage_report` | see §1.1 | 1 flagged (clause `…::4`, cue `shall`) |
| C4 applicability | audit `C4 applicability_eval` | `predicate, evaluated_with, missing_fields`; outcome TRUE/FALSE/UNKNOWN | TRUE |
| Gate | audit `Gate confidence_floor_enforced / failed_pages_gate` | `applicability, has_ocr, min_confidence, requires_review` | human_required |
| C5 conflict, rule, diff | audit `C5 conflict_check / rule_resolution / structural_diff` | `conflicts`, `matched, rule_id, matched_via`, pair counts and statuses | MATCHED `RULE-MSE-COLLATERAL-01`; circular_vs_rule 4 |
| C6 audit | `AuditLog.verify_chain()` | verified, event count, break point | true, 118 |

### 1.8 Per comparison

`diff.*_status ∈ {compared, not_compared_missing_policy, not_compared_missing_rule,
not_compared_missing_both, not_compared_missing_circular, skipped}`.

`Difference.kind ∈ {threshold_moved, condition_absent, exception_missing, action_differs,
date_differs}`.

> Note: the work order lists `threshold_differs` and `scope_differs`. These do not exist in the
> backend; the real kinds are the five above.

### 1.9 Per change intent

`intent_id, obligation_id, gap_type ∈ {policy_redraft, rule_change, policy_vs_rule_drift,
conflict}, is_drift, target{kind,id,version}, current_state, required_state, direction, evidence[],
risk_score, executable=false, human_review_required, review_reasons[]` (plus `model_used`, hidden).

Decisions use the backend's `report.findings.record_decision_2` (sealed in C6) and the API's
hash-chained `decisions.jsonl`.

---

## 2. Track A page diagnostics — where each field comes from

The existing "page inspector" is `src/docintel/inspector.py`
(`inspect_document` → `InspectionResult`, `render_page_png_bytes`, `build_page_overlay_svg`),
used by the Streamlit UI.

| Field | Origin | Available for a finished run? |
|---|---|---|
| `char_count` | `signals.measure`: `len(page.get_text().strip())` | Recompute with `measure()` |
| `text_coverage` | union of text-block rects ∩ page / page area | Recompute |
| `image_count` | `len(page.get_image_info())` | Recompute |
| `image_coverage` | union of image rects ∩ page / page area | Recompute |
| `garble_ratio` | count of U+FFFD / chars | Recompute |
| `alnum_ratio` | alnum / non-whitespace chars | Recompute |
| `thin_vector_count` | drawings with thin rects (outlined text) | Recompute |
| `native_table_count` | `len(page.find_tables().tables)` | Recompute |
| `rotation` | `page.rotation` | Recompute |
| `fragments` | Layer 2 merge; artifact `clauses.*.fragments[]` | Yes (clause fragments). Fragments outside any clause (headers stripped by `strip_headers`) are not in the artefact |
| Route bucket `TEXT_ONLY / HYBRID / OCR_NEEDED / EMPTY` | `router.route()` (9-rule ladder) | Recompute (deterministic), and matches the audit `route` event |
| `reason` | `PageDecision.reason` | Recompute and audit |
| `ocr_regions` | `PageDecision.ocr_regions` | Recompute |
| Fragment bbox, source native/ocr, confidence | `TextFragment` | Yes, artifact |
| Page size in pt | `page.rect` | Yes, PDF |

Router thresholds (`RouterConfig`), shown as markers:
- `empty_max_chars` 20
- `min_thin_vectors_outlined` 12
- `max_garble_ratio` 0.15
- `min_chars_for_alnum_check` 30
- `min_alnum_ratio` 0.30
- `poor_text_max_chars` 120
- `min_image_coverage` 0.08
- `min_text_coverage` 0.02
- `region_min_area_fraction` 0.05
- `scanned_doc_fraction` 0.80

---

## 3. Live event stream

Full ordered list with examples: `docs/ui-prod-discovery.md` §3. Summary of the order:

1. **Track A:** `load → measure×p → route×p → preprocess×p / ocr×p → merge → strip_headers →
   segment → ocr_routing → ocr_region_check×r → process_document`
2. **Layer 3:** `Orchestrator pipeline_started → A1 extract → C1×quotes(a1) → A2 verify →
   C1×quotes(a2) → C3 compare → C3_coverage coverage_check`
3. **Layers 4–6, per obligation:** `C4 → Gate → Layer4 debate_trigger_eval → A3 → A4 →
   A5 adjudicate → A5 debate_ruling_recommendation → Layer4 disputed_obligation_admitted_l5 →
   C2 → C5 conflict_check → C5 rule_resolution → C5 structural_diff → A6 draft_change_intent →
   A6 explain_gaps`
4. **End:** `Layer6 assemble_findings`

The API normalises every one of these to `{seq, ts, stage, kind, role, page, clause, status,
message, detail}` (`src/api/normalise.py`). The raw `actor · action · outcome` is kept in
`detail.raw`.

---

## 4. What already exists

- **`src/api/` (reused).** FastAPI adapter:
  - job runner: one worker process per run, supervisor, cancel, restart-safe
  - SSE with `Last-Event-ID`
  - event normaliser
  - read models: runs, pages, requirements, comparisons, changes, audit, reference
  - auth (argon2, sessions, CSRF, roles, maker-checker)
  - decisions via `record_decision_2`
  - sanitiser that strips model, provider and library names and secrets
  - Tested by 40 pytest tests.
- **`web/` (to be replaced).** React 18 / TS / Vite / Tailwind / Radix / Framer Motion /
  TanStack Query / pdf.js. Inter font, plain-language vocabulary, page-scrolling layout. That is
  the version this order calls generic. The reducer over normalised events (`lib/runState.ts`),
  the SSE hook and the generated API types are reusable; the screens are not.
- **`e2e/`, `tests/test_api/`, `web/tests/`.** Playwright (Chromium and Firefox), recorded-run
  fixtures, axe.

---

## 5. Timings (real runs, 2026-12-15)

| Run | Total | Start→first event | Read (Track A) | a1 | a2 + C1 | C3 | Layers 4–6 | Calls (live / cache) |
|---|---|---|---|---|---|---|---|---|
| 2-page digital | 325.9 s | 31.0 s (cold) | 5.1 s | 134.2 s | 14.5 s | < 0.1 s | 140.3 s | 26 / 0 |
| 2-page scanned | 152.5 s | 2.3 s | 5.8 s (2 OCR pages) | 12.0 s | 16.8 s | < 0.1 s | 115.0 s | 23 / 1 |
| 2-page scanned via API | 145.1 s | 3.4 s | 13.2 s | 0.1 s (cache) | 0.0 s (cache) | — | 128.3 s | 18 / 6 |

Ingestion vs LLM time is derivable per run: Track A spans from `load` to `process_document`;
everything after `pipeline_started` is Layers 3–6.

---

## 6. Backend gaps (what the UI must show as "not reported by backend")

1. **Per-clause progress during `a1` / `a2`.** The batches run concurrently and log once at the
   end, so the live `clauses 37/195` counter cannot be driven by events. The live HUD shows
   `clauses —/N` with "not reported by backend" until `A1 extract` lands.
2. **Clause "particles" between agents.** Per-clause events exist only for C1 (per quote) and for
   Layers 4–6 (per obligation). Particles move only on those real events, not during
   `a1` / `a2` batches.
3. **Per-call agent events live.** `llm_records` (latency, tokens, retries, fallback alias)
   reach the store only at the end of the run. During a run, a node card shows "calls: not
   reported until run end"; after the run, the real numbers.
4. **Page signals for a finished run** are not persisted. The API recomputes them with
   `measure()`/`route()`; that is the backend's own code, deterministic for the same PDF.
5. **Fragments outside clauses** (stripped headers and footers) are not in the artefact.
6. **Debate transcript.** Only `advocate_argument`, `challenger_argument`, `reasoning`,
   `ruling`, `confidence` (no multi-turn transcript).
7. **`threshold_differs` / `scope_differs`** do not exist (see §1.8).
8. **Policy comparisons** need Local service `embedding-model-a`, which is not installed here, so
   `circular_vs_policy` and `policy_vs_rule` show `not_compared_missing_policy`.
9. **Page "reviewed" ticks.** There is no backend concept. They are stored by `src/api/`
   (append-only, per user) and labelled as a reviewer annotation.
10. **Track A wall time** is not in the artefact. It is derived from audit timestamps.
