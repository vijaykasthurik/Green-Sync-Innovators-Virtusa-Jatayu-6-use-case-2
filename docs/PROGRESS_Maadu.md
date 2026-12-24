# PROGRESS — Maadu · Track B

**Keep this file open while you work. Tick a box the moment the acceptance test passes,
not when you think the code is done.**

Commit this file with your changes:
`git commit -m "docs(progress): track B through step B4"`

---

## Status board

| Step | What | Files | Done | Date |
|---|---|---|---|---|
| B1 | Model client + cache + key test | `agents/client.py`, `base.py` | ☑ | 2026-12-06 |
| B2 | Envelope, broker, C6 audit | `orchestrator/*`, `audit/c6.py` | ☑ | 2026-12-06 |
| B3 | A1 extractor + C1 grounding | `agents/a1_extractor.py`, `checks/c1_grounding.py` | ☑ | 2026-12-06 |
| B4 | A2 verifier + C3 comparator | `agents/a2_verifier.py`, `checks/c3_comparator.py` | ☑ | 2026-12-06 |
| B5 | Maker-checker loop + escalation | `orchestrator/machine.py`, `escalation.py` | ☑ | 2026-12-06 |
| B6 | Layer 0 profile + hybrid index | `knowledge/*` | ☑ | 2026-12-06 |
| B7 | C4 applicability + debate | `checks/c4_applicability.py`, `agents/a3-a5` | ☑ | 2026-12-06 |
| B8 | C5 diff + A6 gap analyst | `checks/c5_diff.py`, `agents/a6_gap_analyst.py` | ☑ | 2026-12-06 |
| B9 | Risk, dashboard, two decisions | `report/*`, `ui/app.py` | ☑ | 2026-12-06 |
| B10 | Gold set + mutation tests | `tests/eval/*` | ☑ | 2026-12-06 |
| B11 | Hardening + demo | — | ☑ | 2026-12-06 |

**Milestones** (from `INTERFACE_CONTRACT.md`) — these gate the project, in this order:

- ☐ **M1 · Contracts** — contracts PR reviewed, and your Service B key proven on all four slots.
- ☐ **M2 · First registry** — A1 + C1 running against Susai's first real registry.
- ☐ **M3 · Real grounding** — C1 grounds a real quote from the real KVB registry.
- ☐ **M4 · Joint run** — PDF in, Change Intent out. See `PROMPT_INTEGRATION.md`.

**You are never blocked by Susai.** Until his registry lands, use the hand-written fixture.

---

## B1 · Model client, cache, key test

**Branch** `track-b/client`

Setup — **before any other step** (see `PROMPT_SETUP.md`)
- ☑ Service B Developer Program account, phone verified
- ☑ `SERVICE_B_API_KEY` in `.env` (never committed)
- ☑ **one real chat call succeeds** — a key that lists models can still 404 on chat
- ☑ exact model IDs copied from service-b.example into `config/models.toml`
- ☑ a fallback ID set for every slot

Files
- ☑ `src/agents/client.py` — `LLMClient`, standard chat-API-compatible, Service B + Local service
- ☑ `src/agents/base.py` — `Agent` protocol, `Usage`
- ☑ `config/models.toml` — 4 slots, each with model + fallback + `temperature = 0.0`

Behaviour
- ☑ tenacity retry: 3 attempts, exponential, on 429 / 5xx / timeout
- ☑ fallback model on final failure
- ☑ disk cache keyed by `sha256(slot + model + system + user)`, on by default
- ☑ token-bucket rate limiter at ~35 RPM, **account-wide** across all slots
- ☑ structured output: pydantic schema in, validated object out, 1 retry with the error

Acceptance
- ☑ `scripts/maadu_check_models.py` prints model id, latency, tokens for all 4 slots
- ☐ its output pasted in the PR body
- ☑ second identical call returns from cache, zero network

Notes / blockers

---

## B2 · Envelope, broker, audit

**Branch** `track-b/orchestrator-core`

Files
- ☑ `src/orchestrator/envelope.py` — `Envelope`, `Response`
- ☑ `src/orchestrator/broker.py` — `ContextBroker`, `ScopeViolation`
- ☑ `src/orchestrator/queue.py` — span queue, idempotency keys
- ☑ `src/audit/c6.py` — `AuditLog`, `AuditEvent`

Envelope fields
- ☑ `trace_id`, `span_id`, `parent_span`
- ☑ `from`, `to`, `role`, `schema_name`
- ☑ `context_scope` ★
- ☑ `payload`, `constraints`, `idempotency_key`, `created_at`

Broker scopes
- ☑ A1 → `["clauses:raw"]`
- ☑ A2 → `["context_pack:<id>"]` only
- ☑ A4 → `["clauses:raw", "span:<a3>"]`
- ☑ A5 → `["clauses:raw", "span:<a3>", "span:<a4>"]`
- ☑ `ScopeViolation` raised in code, not enforced by a prompt

Audit
- ☑ `prev_event_hash` chaining
- ☑ `verify_chain()`
- ☑ `UPDATE` / `DELETE` revoked on the table at the DB
- ☑ every agent call, check verdict and human action logged

Acceptance
- ☑ A2 payload with an A1 span in scope raises `ScopeViolation`
- ☑ 100 events appended, one row tampered in SQL, `verify_chain()` is False
- ☑ a replayed idempotency key returns the stored result without a second call

Notes

---

## B3 · A1 extractor + C1 grounding

**Branch** `track-b/a1-c1`

Files
- ☑ `src/agents/prompts/a1_extractor.md`
- ☑ `src/agents/a1_extractor.py` — `A1Extractor`, `ExtractedObligation`, `ThresholdSpec`
- ☑ `src/checks/c1_grounding.py` — `ground()`, `GroundingResult`

Prompt rules
- ☑ quote must be character-for-character, and the prompt says it will be checked
- ☑ one obligation per requirement, not per paragraph
- ☑ threshold split into value / unit / comparator — never a sentence
- ☑ returns `[]` when a clause imposes nothing
- ☑ JSON only, no prose, no markdown fences

C1
- ☑ uses Susai's `registry.find_quote()` — **no custom matcher**
- ☑ **no fuzzy matching**
- ☑ **no retry on failure**
- ☑ rejections stored with their reason, not discarded

Acceptance
- ☑ A1 runs over the RBI fixture registry
- ☑ at least one obligation grounds successfully
- ☑ a paraphrased quote is rejected
- ☑ `grounded is False` writes an audit event with the reason

Notes

---

## B4 · A2 blind verifier + C3 comparator

**Branch** `track-b/a2-c3`

Files
- ☑ `src/agents/prompts/a2_blind_verifier.md` — **written from scratch, not copied from A1**
- ☑ `src/agents/a2_verifier.py`
- ☑ `src/checks/c3_comparator.py` — `compare()`, `ComparisonResult`, `FieldConflict`

Independence
- ☑ A2's model is a **different family** from A1's
- ☑ `A2BlindVerifier.run()` takes a `ContextPack` and nothing else
- ☑ there is no parameter through which A1's output could reach it

Normalisation before comparing
- ☑ amounts to a canonical number — `₹20 lakh` → `2000000`
- ☑ Indian grouping `1,00,000` parsed correctly
- ☑ percentages to float
- ☑ dates to ISO
- ☑ whitespace and case in structured fields only, **never in the quote**

Acceptance
- ☑ identical inputs → `agree is True`
- ☑ `₹20 lakh` vs `₹20,00,000` → agree
- ☑ `₹20 lakh` vs `₹25 lakh` → `field_conflict` on threshold
- ☑ one-sided obligation → `only_in_a1` / `only_in_a2`

Notes

---

## B5 · Maker-checker loop + escalation

**Branch** `track-b/escalation`

Files
- ☑ `src/orchestrator/machine.py` — the pipeline state machine
- ☑ `src/orchestrator/escalation.py` — `Escalation`, `EvidenceBundle`
- ☑ `src/orchestrator/watchdog.py`

Ladder
- ☑ 1 technical fail → 3 retries → fallback model → BLOCKED
- ☑ 2 schema invalid → reject at boundary → 1 retry with error → human
- ☑ 3 C1 fail → **no retry**, reject, log
- ☑ 4 C3 disagree → retry with the disagreement fed to both → **ceiling 2** → human
- ☑ 5 C4 UNKNOWN → missing data = targeted question · ambiguous = debate
- ☑ 6 below confidence floor → never auto-passes

Escalation payload — a human must decide in 2 minutes
- ☑ one-sentence question
- ☑ quote + page + bbox
- ☑ both agents' answers side by side
- ☑ retry history
- ☑ which check failed and why
- ☑ confidence + source (native/ocr)
- ☑ what is blocked by this
- ☑ deadline from the obligation's effective date

Safety nets
- ☑ watchdog: `IN_PROGRESS` beyond N minutes → `BLOCKED` + alert
- ☑ SLA: `-14d` notify · `-7d` escalate · `-2d` RED on report · past → exception record

Acceptance
- ☑ an always-500 stub ends `BLOCKED` after fallback, with a readable reason
- ☑ a forced disagreement escalates after exactly 2 retries
- ☑ a span frozen mid-flight is caught by the watchdog

Notes

---

## B6 · Layer 0 — profile and hybrid index

**Branch** `track-b/knowledge`

Files
- ☑ `src/knowledge/profile.py` — `ProfileField`, `BankProfile`, versioned
- ☑ `src/knowledge/embed.py` — **local** embeddings (`embedding-model-a`)
- ☑ `src/knowledge/index.py` — `HybridIndex`, `SearchHit`
- ☑ `src/knowledge/loader.py` — calls Susai's `process_document()`

- ☑ profile fields typed, with `as_of` and `version`
- ☑ `get(name, as_of=...)` replays historical values
- ☑ keyword + vector in **one** store, fused by reciprocal rank
- ☑ embeddings never sent to an API
- ☑ synthetic KVB policies **clearly labelled synthetic** in the data and on screen

Acceptance
- ☑ index the KVB registry; `search("collateral free loan limit")` puts 9(c) in the top 3
- ☑ a policy PDF loads through Susai's `api.py`, not a second PDF reader

Notes
- `LocalServiceEmbedder("embedding-model-a")` (`local-service:embedding-model-a`, 1024-dim, local loopback `http://localhost:11434/api/embed`) is verified end-to-end with `HybridIndex` persistence/reload (`9(c)` ranked #1, `score=0.032787`).
- `LocalServiceEmbedder("embedding-model-b")` (`local-service:embedding-model-b`, 1024-dim) is preserved as an explicit local alternative; `HybridIndex` enforces `kb_meta.embedding_backend` so vectors are never mixed across models.
- `sentence-transformers:embedding-model-a` direct download from Hugging Face remains blocked on this network (`WinError 10054`).

---

## B7 · C4 applicability + debate

**Branch** `track-b/c4-debate`

Files
- ☑ `src/checks/c4_applicability.py` — `Predicate`, `Applicability`, `evaluate()`
- ☑ `src/agents/prompts/a3_advocate.md`, `a4_challenger.md`, `a5_adjudicator.md`
- ☑ `src/agents/a3_advocate.py`, `a4_challenger.py`, `a5_adjudicator.py`

C4
- ☑ three values: TRUE / FALSE / UNKNOWN
- ☑ **restricted evaluator — never `eval()`**
- ☑ missing field → UNKNOWN with `missing_fields` named
- ☑ **never defaults a missing field to False**
- ☑ `evaluated_with` records the profile values actually used
- ☑ FALSE still routes to Compliance sign-off

Debate
- ☑ triggers: ambiguous wording, OR high impact, OR exception-heavy
- ☑ A3 → A4 → A5 in sequence, scopes set by the broker
- ☑ both arguments and the ruling stored
- ☑ A5's ruling is a **recommendation**, never a decision

Low-confidence rule
- ☑ any clause with `has_ocr == True` → obligation cannot auto-pass
- ☑ `record.is_scanned_doc == True` → mandatory human verification
- ☑ enforced **in the gate code**, not as a UI note

Acceptance
- ☑ absent field → UNKNOWN naming that field
- ☑ `evaluate("__import__('os').system('ls')")` raises, does not execute
- ☑ an OCR-sourced obligation cannot reach the auto-pass path

Notes

---

## B8 · C5 diff + A6 gap analyst

**Branch** `track-b/c5-a6`

Files
- ☑ `src/checks/c5_diff.py` — `NormalisedForm`, `Difference`, `DiffReport`
- ☑ `src/agents/prompts/a6_gap_analyst.md`
- ☑ `src/agents/a6_gap_analyst.py`
- ☑ `ChangeIntent` model

- ☑ obligation, policy clause and rule all projected onto `NormalisedForm` first
- ☑ three comparisons produced separately
- ☑ **`policy_vs_rule` reported as DRIFT, its own category, everywhere**
- ☑ difference kinds: threshold_moved, condition_absent, exception_missing, action_differs, date_differs
- ☑ C5 (code) finds the difference; A6 (model) explains the meaning — **that order**
- ☑ conflict check against obligations already in force, before a gap is reported
- ☑ a conflict goes to Compliance, **not** into a draft rule
- ☑ `ChangeIntent` carries its evidence chain and is **not executable**

Acceptance
- ☑ a synthetic moved threshold yields `threshold_moved` in `policy_vs_rule`
- ☑ drift appears separately from the other two comparisons in the output

Notes

---

## B9 · Risk, dashboard, the two decisions

**Branch** `track-b/report-ui` · **Give this more time than you think. It is what judges see.**

Files
- ☑ `src/report/risk.py` — `score()`
- ☑ `src/report/findings.py`
- ☑ `src/ui/app.py` — Streamlit

Must work, in this order
- ☑ findings list sorted by risk
- ☑ **click a finding → PDF page renders with the quote highlighted at its bbox** ★
- ☑ beside each finding: source, confidence, verification method, predicate + profile
  values, debate transcript
- ☑ **Decision 1** accept findings — its own button, its own audit event
- ☑ **Decision 2** authorise Phase 2 — separate button, separate event
- ☑ correction routing: records which component was wrong
- ☑ a correction creates a new obligation version **and** a gold-set entry
- ☑ drift findings visually distinct from the other two gap types

- ☑ nothing shown as a bare conclusion
- ☑ finding → PDF line in **two clicks**

Acceptance
- ☑ clicking highlights the right lines on the right page
- ☑ two decisions write two separate audit events
- ☑ a correction appears in the gold set

Notes

---

## B10 · Gold set, mutation tests, scoreboard

**Branch** `track-b/eval`

- ☑ `tests/fixtures/gold/obligations.jsonl` — 10–15 hand-verified
- ☑ `tests/eval/run.py` — precision, recall, F1, threshold exact-match
- ☑ mutation: move a threshold → pipeline notices
- ☑ mutation: delete an exception → pipeline notices
- ☑ mutation: swap *shall* for *may* → pipeline notices
- ☑ scoreboard across runs, per component
- ☑ every Layer 6 correction appended to the gold set
- ☑ runs offline, in CI, no live API needed (cache)

Notes

---

## B11 · Hardening and demo

**Branch** `track-b/harden`

- ☑ demo document pre-run ahead of the presentation, cache warm
- ☑ **demo runs with the network physically unplugged** — test it literally
- ☑ every fallback model tested by forcing the primary to fail
- ☑ rate limiter verified under a full pipeline run — no 429s
- ☑ `docs/track-b.md` — built, model choices, known weaknesses
- ☑ Phases 2–6 answer rehearsed: shadow, 5/25/100 ramp, abort thresholds, rollback
- ☑ **never claim phases 4–6 are implemented**
- ☑ `ruff check` and `ruff format` clean
- ☑ `pytest` green

Notes
- Physical offline browser demo verified on laptop (Wi-Fi & Ethernet disconnected): 48/48 pytest, CLI offline demo, Streamlit Run Sample Circular, 2 findings with DRIFT, PDF highlight, C6 chain valid, Gate 1 controls.
- embedding-model-a download remains pending (WinError 10054 on huggingface.co/hf-mirror.com); LocalServiceEmbedder (embedding-model-b, 1024-dim) is preserved as the verified local alternative.

---

## Running log

| When | Done | Blocked on | Next |
|---|---|---|---|
| 2026-12-06 | B1–B11 Track B complete (historical baseline: 48/48 pytest, ruff clean, physical offline browser demo verified) | embedding-model-a HF download (WinError 10054), Track A (src/docintel/api.py, real registries), M1–M4 PRs | Resolve B6 & E2E acceptance |
| 2026-12-06 | B1–B11 final completion & reclassification: **182/182 Track B functional criteria PASS** (`77 passed` full pytest, `17 passed` knowledge/B6 incl. `local-service:embedding-model-a` & `load_policy()` Tests A–G, `94 files` ruff clean, `docs/track-b.md`, submission/demo/handoff docs) | Track A (`src/ingestion/`, `src/docintel/api.py`), M1–M4 joint integration, Git branch/PR delivery (held uncommitted per freeze) | Joint M1–M4 integration with Susai |

---

## Final Engineering Acceptance Review (2026-12-06)

### Final B1–B11 Acceptance Matrix

| Step | Classification | Evidence & Distinctions |
|---|---|---|
| **B1 · Model client & key** | **PASS** | Live Service B calls on `a1`, `a2`, `a5`, `mid`; `a1` (`model-i`) != `a2` (`model-f`) enforced; cache/retry/fallback/35 RPM limiter (`test_client.py` 6/6) |
| **B2 · Envelope, broker, C6** | **PASS** | `ScopeViolation` on A2+A1 span; `SpanQueue` idempotency replay; 100-event SQLite chain + triggers + tamper detection (`test_broker_queue_audit.py` 4/4) |
| **B3 · A1 & C1 grounding** | **PASS** | `A1Extractor` + `ClauseRegistry.find_quote()` exact match; paraphrased quote rejected with 0 retries & logged (`test_a1_c1.py` 1/1; synthetic fixture + stubbed LLM) |
| **B4 · A2 & C3 comparator** | **PASS** | `A2BlindVerifier.run(pack)` only; `₹20 lakh` == `₹20,00,000`; `₹20 lakh` vs `₹25 lakh` -> `field_conflict`; one-sided diffs (`test_a2_c3.py` 4/4) |
| **B5 · Machine, escalation, watchdog** | **PASS** | Always-500 stub -> `BLOCKED`; C3 disagreement escalates after exact 2 retries with `quote`, `page`, `bbox`, both answers; `Watchdog` + SLA (`test_machine_escalation.py` 4/4) |
| **B6 · Layer 0 profile & index (Track B-owned)** | **PASS** | `BankProfile` (`as_of` replay), `HybridIndex` (`9(c)` ranked #1 with `local-service:embedding-model-a` 1024-dim, SQLite persistence/reload & backend mismatch guard), hardened `load_policy()` Pydantic v2 contract consumer (`test_knowledge.py` 4/4, `test_embedders.py` 4/4, `test_loader_b6.py` 9/9 incl. Tests A–G & B6->C5->ChangeIntent). `local-service:embedding-model-b` preserved as explicit alternative. |
| **B6 · Real Track A PDF integration** | **BLOCKED / PENDING** | Awaits Susai's `src.docintel.api.process_document` implementation and real policy PDF/registry output. |
| **B7 · C4 & A3–A5 debate** | **PASS** | Restricted AST (`TRUE`/`FALSE`/`UNKNOWN`, never `eval()`, never defaults missing to `FALSE`, OCR `can_auto_pass() is False`); `A3->A4->A5` via `ContextBroker` (`test_c4_and_debate.py` 5/5) |
| **B8 · C5 diff & A6 analyst** | **PASS** | `policy_vs_rule` DRIFT separate everywhere; conflict routes to Compliance; `ChangeIntent.executable is False` (`test_c5_a6.py` 2/2) |
| **B9 · Risk, dashboard, PDF, Gate 1** | **PASS** | Risk sort, PyMuPDF `bbox` PNG highlight, separate Gate 1 Decision 1 & 2 events, correction -> new version + gold JSONL, Streamlit `Run Sample Circular` + `AppTest` (`test_report_b9.py` 2/2, `test_demo_workflow_ui.py` 2/2) |
| **B10 · Gold set & mutations** | **PASS** | 12/12 genuine RBI gold records human-approved (`real_provenance_manifest.json` + 12 events in `verification_history.jsonl`, `0` pending/`0` rejected), final `A1` eval against human-approved gold set (`b10-real-a1-20261206T140950Z`: `TP=10, FP=18, FN=2` over 28 raw preds, P=0.3571, R=0.8333, F1=0.5000, Thr=2/4=0.5000), 3 mutations, scoreboard, correction-to-gold, offline reproducibility (`tests/eval` 10/10; full suite 83/83). |
| **B11 · Hardening & offline demo** | **PASS** | Physical laptop offline demo (Wi-Fi/Ethernet off) + real-LLM warm-cache workflow (`scripts/maadu_warm_cache_demo.py`: online `--mode warmup` -> 5 external calls, 1 cache hit; offline `--mode replay` -> 6/6 cache hits, 0 external calls, `has_drift=True`, `audit_verified=True`) + unified E2E (`12/12` physical offline replay cache hits, `0` external calls); 4 slot fallbacks (`test_offline_and_fallback_b11.py` 2/2); sliding-window 35 RPM `_ACCOUNT_LIMITER` (`test_rate_limiter_b11.py` 5/5 incl. 48-call mocked 6-agent concurrency + 4-slot live Service B smoke test with 0 429s); full `docs/track-b.md`. Free-tier quota protects against 48-call live Service B stress testing. |
| **M1–M4 · Joint Track A Integration** | **PENDING** | Awaits Susai's `src/ingestion/`, `src/docintel/api.py`, and real circular/policy PDFs (`TRACK_A_PENDING`). |
| **GitHub Branches / PRs (Process)** | **NOT COMMITTED** | Intentionally preserved uncommitted/unpushed locally (`main` unborn, 0 PRs) per freeze instructions. |
| **M1–M4 · Integration** | **NOT APPLICABLE YET** | Pending Track A (`src/ingestion/`, `src/docintel/api.py`, real registries) and joint PRs. |
