# UI production — Stage 0 discovery

Base commit: `66e3302` (`integration/fix-round-2` = `ocr/primary-and-accuracy` = `ui/v2` HEAD).
Branch: `ui/production` (git worktree `../ui-production`; the `ui/v2` working tree and its
uncommitted Streamlit work were left untouched).
Date: 2026-12-15. Machine: Windows 11, Python 3.11.15 (fresh `uv` venv — both `.venv` folders
copied into the workspace point at an interpreter on another machine and do not start).

Recorded event streams and artefacts from the two runs below are committed as fixtures in
`tests/test_api/fixtures/recorded/{digital,scanned}/` and drive the normaliser tests.

---

## 1. One small circular through the backend, the way the API calls it

The API calls the same function the CLI calls, in a separate process, with a per-run
`STORAGE_DIR` and shared caches (exactly how `src/api/worker.py` does it):

```
STORAGE_DIR=<run>/backend  LLM_CACHE_DIR=storage/llm_cache  OCR_CACHE_DIR=storage/ocr_cache
python -m scripts.run_pipeline <pdf> --profile tests/fixtures/standalone/bank_profile.json \
    --rules tests/fixtures/standalone/rule_repository.json \
    --active-obligations tests/fixtures/standalone/active_obligations.json --out <run>/artifact.json
```

| | Digital (`rbi_msme_amendment_2026.pdf`, 2 p) | Scanned (`rbi_msme_amendment_2026_scanned.pdf`, 2 p) |
|---|---|---|
| Process start → first audit event (imports, model load) | 31.0 s (cold) | 2.3 s (warm OS cache) |
| Read (Track A: load → segment → pack) | 5.1 s | 5.8 s (2 pages OCR) |
| Read done → Layer 3 start | 0.3 s | 0.0 s |
| First reader (A1) | 134.2 s | 12.0 s |
| Second reader (A2) + C1 | 14.5 s | 16.8 s |
| Compare readers (C3 + coverage) | < 0.1 s | < 0.1 s |
| Layers 4–6 (C4, debate, C2, C5, A6) per requirement | 140.3 s | 115.0 s |
| **Total** | **325.9 s** | **152.5 s** |
| External AI calls (live / cache) | 26 / 0 | 23 / 1 |
| HTTP 429 retries | 0 | 0 |
| Clauses → requirements | 6 → 6 (all disputed) | 8 → 6 (all disputed) |
| Audit events, chain verified | 104, yes | 118, yes |

Policy comparison was **not** included in these runs: see §6 and §7 (no local embedding service on
this machine). Both runs therefore show `circular_vs_policy_status = not_compared_missing_policy`.

## 2. Entry function

`scripts/run_pipeline.py::run_end_to_end`

```python
def run_end_to_end(pdf_path, profile_path, *, doc_type=DocType.CIRCULAR, policy_pdf_path=None,
                   rules_path=None, active_obligations_path=None, out_path=None, offline=False,
                   retry_ceiling=None, seed=None, use_cache=True) -> dict[str, Any]
```

* Inputs: circular PDF path, BankProfile JSON path, optional policy PDF, rule repository JSON,
  active obligations JSON, output path.
* Output: the run artefact dict (also written to `out_path`), plus
  `STORAGE_DIR/runs/<trace_id>.json` (`TrackBRunResult`, via `RunStore`) and
  `STORAGE_DIR/audit/<trace_id>.db` (C6 audit chain).
* **Blocking**, synchronous, minutes long. No callback/progress parameter.
* `trace_id` is generated inside as `run-<UTC yyyymmddTHHMMSSZ>` — two runs started in the same
  second in the same `STORAGE_DIR` would collide. The API therefore gives every run its own
  `STORAGE_DIR`.
* Safe in a separate process: yes. All state is under `STORAGE_DIR` plus the shared LLM/OCR caches
  (file-per-key) and the ingestion SQLite (`DATABASE_URL`). Settings are read from env at import
  time (`src/contracts/settings.py`), so env must be set before importing — the worker does this.
* It is in `scripts/`, not `src/`; the API imports it unchanged.

## 3. Progress source

There is no callback from `run_end_to_end`. `run_layer2_pipeline` has an `on_event` callback, but
`run_end_to_end` does not pass one; instead it binds the run's `AuditLog` with
`track_a_audit_context`, so Track A stage events land in the **audit log**. The audit log is a
SQLite file that commits after every append, so another process can tail it read-only by `seq`.
**The audit log is the only live progress source.** Nothing is printed to stdout during a run
except the final summary line; the LLM client does not log retries/fallbacks — they are only in
the artefact at the end (`per_key_telemetry`, `http_429_count`, `models.*.used_fallback`).

Events seen, in order (actor · action · outcome), one example each:

| # | Event | Example payload (trimmed) | Tells the UI |
|---|---|---|---|
| 1 | TrackA · load · started/completed | `{"detail":"loaded 2 pages","page":null}` | Read started; **total pages** |
| 2 | TrackA · measure · started/completed (per page) | `{"detail":"chars=1514 t_cov=0.353 i_cov=0.004","page":1}` | page measured |
| 3 | TrackA · route · completed (per page) | `{"detail":"text_only: trustworthy native text","page":1}` / `"ocr_needed: image-only page"` | **digital vs scanned per page** |
| 4 | TrackA · preprocess · started/completed (per scanned page) or skipped | `{"detail":"prepared 300dpi","page":1}` | scan prep |
| 5 | TrackA · ocr · started/completed (per page) or skipped | `{"detail":"engine=<engine> regions=1","page":1}` | **OCR page done** (engine name stripped) |
| 6 | TrackA · merge / strip_headers / segment · started/completed | `{"detail":"segmented 6 clause(s)"}` | clause count |
| 7 | TrackA · ocr_routing · ok | `{"is_scanned_doc":true,"ocr_page_count":2,"failed_pages":[]}` | doc-level scan summary |
| 8 | TrackA · ocr_region_check · ok (per OCR region) | `{"gate_passed":true,"fell_back":false,"gate_failures":[]}` | OCR quality gate, fallback |
| 9 | TrackA · process_document · ok | `{"clause_count":6,"review_clause_count":0,"used_fallback":false}` | **Read finished** |
| 10 | Orchestrator · pipeline_started · `<mode>` | `{"clauses":6}` | Layer 3 begins |
| 11 | A1 · extract · ok/BLOCKED | `{"count":3,"quarantined":0}` | **First reader finished** (one event for all batches) |
| 12 | C1 · quote_grounding · grounded/rejected (per quote) | `{"agent":"a1","clause_id":…,"char_offset":4,"quote":…}` | **exact wording found** per quote |
| 13 | A2 · verify · ok/BLOCKED | `{"count":5,"quarantined":0}` | **Second reader finished** |
| 14 | C1 · quote_grounding (agent a2) | as above | |
| 15 | C3 · compare · agree/disagree | `{"a1_count":3,"a2_count":5,"agreed_count":0,"conflicts":2}` | **Compare readers result** |
| 16 | C3_coverage · coverage_check · CLEAR/GAP_FLAGGED | `{"clauses_with_language_no_obligation":1,"flagged_clauses":[…]}` | **gap finder** |
| 17 | Orchestrator · pipeline_halted · BLOCKED (only on halt) | `{"escalations":["technical"]}` | run halted at Layer 3 |
| 18 | C4 · applicability_eval · TRUE/FALSE/UNKNOWN (per requirement) | `{"predicate":"bank_category in (…)","missing_fields":[]}` | applies to the bank? |
| 19 | Gate · confidence_floor_enforced · human_required | `{"has_ocr":true,"min_confidence":0.984}` | needs a person |
| 20 | Layer4 · debate_trigger_eval · triggered/skipped | `{"results":{"has_l3_disagreement":true,…}}` | second opinion starts |
| 21 | A3 · advocate_argument · ok | `{"argument_preview":"The obligation applies because…"}` | **Advocate done** |
| 22 | A4 · challenger_argument · ok | `{"argument_preview":"The obligation may not apply…"}` | **Challenger done** |
| 23 | A5 · adjudicate · success | `{"adjudication_id":…,"attempt_role":"primary"}` | **Judge done** |
| 24 | A5 · debate_ruling_recommendation · applies/does_not_apply/cannot_determine | `{"confidence":0.95,…model names…}` | **ruling** |
| 25 | Layer4 · disputed_obligation_admitted_l5 / disputed_obligation_closed | `{"confidence":0.95,"requires_review":true}` | disputed item continues / closed |
| 26 | C2 · number_double_read · agree/disagree (per requirement) | `{"extracted":[2000000.0,"inr","<="],"status":…}` | **numbers checked twice** |
| 27 | C5 · conflict_check · CLEAR/CONFLICT | `{"conflicts":[]}` | conflicts with active requirements |
| 28 | C5 · rule_resolution · MATCHED/UNMATCHED | `{"rule_id":"RULE-MSE-COLLATERAL-01","matched_via":…}` | system rule found? |
| 29 | C5 · structural_diff · GAP/DRIFT | `{"circular_vs_rule":4,"circular_vs_rule_status":"compared","circular_vs_policy_status":"not_compared_missing_policy",…}` | **each comparison result** |
| 30 | A6 · draft_change_intent · ok | `{"gap_types":["rule_change"],"intent_count":1}` | **suggested change drafted** |
| 31 | A6 · explain_gaps · ok | `{"intents":["rule_change"]}` | |
| 32 | Gate · failed_pages_gate · blocked_change_intent | | change blocked by unreadable page |
| 33 | POLICY_EXTRACT · quarantine_obligation | | policy item set aside (policy runs only) |
| 34 | Layer6 · assemble_findings · ok | `{"count":6}` | **Run analysis finished** |

What the backend does **not** tell live, so the UI does not show it:

* **Per-clause progress of the first and second readers.** A1 and A2 run all clause batches
  concurrently (`ThreadPoolExecutor`, up to 4) and emit one event when all batches are done. During
  A1 (134 s in the digital run) the UI can show only "working" and elapsed time — no
  "clause 37 of 195" counter. The C1 events that follow carry clause ids, so the requirement list
  fills in at that moment, not one by one during reading.
* **Provider retries / fallbacks.** Not emitted live. Shown after the run from the artefact.
* **Policy preparation.** When a policy is included, `load_policy` + `extract_policy_forms` run
  between `process_document` and `pipeline_started` with no events (except quarantines). The UI shows
  the gap as "Preparing your bank policy for comparison" — that label comes from the code order, not
  from an event, and has no counter.
* Clause-level start/finish for Layers 4–6 is per requirement (span id = obligation id), not per clause.

## 4. Existing HTTP code

None. `grep -r fastapi|flask|APIRouter src` is empty. `src/ingestion/fetch.py`/`watcher.py` fetch
RBI feeds (client side). `src/ingestion/validate.py::validate_pdf(body, content_type, min_bytes)`
checks `%PDF` magic bytes and a minimum size (2048 bytes) and raises `DocIntelError` — **the API reuses
it** for upload validation. `src/docintel/router.py::measure_and_route_document(doc)` classifies every
page (`text_only` / `hybrid` / `ocr_needed` / `empty`) — **the API reuses it** to show digital vs
scanned page counts before a run starts. No new classification logic is written in `src/api`.

## 5. Approve / apply-change function

**Apply: none.** `ChangeIntent.executable` is `Literal[False]`; nothing in the backend changes a live
rule or policy.

**Approve: exists.** `src/report/findings.py`:

* `record_decision_1(finding, *, accepted, actor, audit_log, trace_id) -> str` — "Are these findings
  correct?"
* `record_decision_2(finding, *, authorised, actor, audit_log, trace_id) -> str` — "Should work
  begin on changing live rules (Phase 2)?"

Both append to the run's C6 audit chain and return the new event hash. They work on a `Finding`
(one per requirement), not on an individual change intent, and do not persist the decision anywhere
except the audit log. The API calls `record_decision_2` (authorised / not_authorised) for the finding
that owns the change, with `actor="human:<user id>"`, shows the returned hash, and keeps the note and
maker-checker record in its own append-only, hash-chained `decisions.jsonl` (the backend functions have
no note field). The UI says "Approved — recorded. The rule is updated through the bank's change
process." It never claims a live rule changed.

## 6. Stored policies and rules

There is no reference-data store in the backend. Reference inputs are file paths passed per run:

| Input | Stored file | Loaded by |
|---|---|---|
| Bank profile | `tests/fixtures/standalone/bank_profile.json` | `BankProfile.model_validate_json` |
| Bank policy | `tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf` (25 p, 117 clauses) | `knowledge.loader.load_policy` → `HybridIndex(OllamaLocalEmbedder("bge-m3"))` → `extract_policy_forms` (A1 on top candidate clauses) |
| System rules | `tests/fixtures/standalone/rule_repository.json` (rule id, version, status, dsl, last_changed) | `checks.c5_diff.load_rule_repository` |
| Active obligations | `tests/fixtures/standalone/active_obligations.json` | `knowledge.loader.load_active_obligations` |

These are what the integration docs use (`docs/integration.md`). The API exposes them read-only via
`/api/reference` and passes them to every run. Paths are configurable (`API_REFERENCE_*`).

> **Changed, 25 December 2026.** The system rules now come from the rule store and the policy from the
> policy store. See the settings table in [ui-prod-runbook.md](ui-prod-runbook.md).

**Policy needs a local embedding service.** `run_end_to_end` hard-codes
`OllamaLocalEmbedder("bge-m3")` when a policy PDF is given. No Ollama is installed on this machine, so a
run with the policy raises `RuntimeError: Cannot connect to local Ollama…`. The API has
`API_POLICY_MODE=auto|required|off`; in `auto` it checks the service before starting and, if it is down,
runs without the policy and the UI shows "Circular ↔ Policy: Not checked — the policy comparison service
is not running". It is never shown as "no differences".

## 7. Errors and warnings seen

| Where | What |
|---|---|
| Environment | Both copied `.venv` folders reference `C:\Users\akash s.m\…\python.exe`; unusable. Rebuilt with `uv venv --python 3.11`. |
| Environment | No Ollama / `bge-m3` → policy comparison cannot run (above). Also blocks `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` in the existing suite. |
| Environment | `liteparse` extra (`[ocria]`) not installed; OCR still reported `ocria-nano` because results came from the OCR cache copied from the original checkout. A cold scanned page would fall back to the Apache-2.0 path, recorded by the backend as `used_fallback`. |
| Backend | Cold start takes ~31 s before the first event (imports + model load). The UI shows "Starting the reading engine" from the worker's own lifecycle event during this time. |
| Backend | A1 produces one event after ~134 s on a 2-page circular — long silent stretch (see §3). |
| Backend | All 6 requirements in both runs were disputed by C3 (A1 found 3/2, A2 found 5). Independence note in the artefact: both readers run on the same model family → agreement is prompt-level only. The UI surfaces this as the run-health flag "Both readers use the same kind of AI — agreement is weaker evidence". |
| Backend | `trace_id` has 1-second resolution (collision risk in a shared `STORAGE_DIR`). Worked around by per-run storage, not fixed. |
| Backend | Model names appear in audit payloads (`A5 debate_ruling_recommendation`, `A6 draft_change_intent`, `l3_dispute_detail.*.model_used`, `ChangeIntent.model_used`) and OCR engine names in Track A details. Stripped by `src/api/sanitize.py` before reaching the browser. |
| Test data | `synthetic_rbi_msme_directions_2026_65p.pdf` named in the work order does not exist anywhere in the workspace. The 161-page `rbi_prepayment_charges.pdf` exists. |
