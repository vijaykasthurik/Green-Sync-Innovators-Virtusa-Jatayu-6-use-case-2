# PROMPT — Maadu · Track B · Agents, Checks, Orchestration and Report

**Project:** Virtusa Jatayu S6 · Use case 2 · Regulatory Circular to Live Rule Engine
**Team:** Green Sync Innovators
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2
**Your scope:** Layer 0 (index + profile), Layers 3, 4, 5, 6, the orchestrator, C6 audit
**Your folders:** `src/knowledge/`, `src/agents/`, `src/checks/`, `src/orchestrator/`, `src/audit/`, `src/report/`, `src/ui/`

> Read `PROJECT_OVERVIEW.md` and `INTERFACE_CONTRACT.md` before this file.
> Each step has exact signatures and an acceptance test, so an AI coding assistant working
> from a section cannot invent an interface that Susai's half will not produce.

---

# PART 1 — CONCEPTUAL. What you are actually building and why.

## 1.1 Your job in one sentence

Turn clauses into decisions a bank can defend to a regulator.

The model is the least important part of your half. Anyone can prompt a model to list
obligations from a circular. What makes this a product is everything around it: the second
independent read, the code that checks the quote is real, the three-valued logic that
refuses to guess, and the audit trail that answers *why does this rule exist* two years
later.

## 1.2 The principle, applied to your half

> **AI interprets, code verifies, humans authorise.**

| Step | Who | Example |
|---|---|---|
| interpret | A1 | "this clause prohibits pre-payment charges on MSE business loans" |
| verify | C1 | is `bank shall not levy any pre-payment charges` actually in the source? |
| authorise | human | Compliance accepts the finding, then separately authorises Phase 2 |

If you find yourself writing a model call that *decides* something, stop. Models produce
claims. Code produces verdicts. Humans produce decisions.

## 1.3 Maker-checker, and the mistake that kills it

Two models read the same clauses. Code compares their answers. On disagreement, retry
twice, then a human sees both.

The whole thing is worthless if the two models make **the same** mistake. That happens
when:

- **they are the same model.** A1 and A2 must be **different families**. model-k for one,
  model-f or GLM for the other. This is a design requirement, not a tuning choice.
- **A2 can see A1's output.** This is why there is no blackboard and no shared scratchpad.
  A2 receives a `ContextPack` and nothing else.
- **they share a prompt.** Write A2's prompt independently. Do not copy A1's and change a
  word. Different phrasing produces different failure modes, which is the point.

A2 is not a reviewer. It does not know A1 exists.

## 1.4 Why agents never escalate

You will be tempted to add `"if unsure, set needs_human: true"` to a prompt. Do not.

1. A model's self-reported confidence is not evidence. It says 95% and is wrong.
2. A model that **can** escalate can also **not** escalate. The dangerous case — confident
   and wrong — is precisely the case where it will not raise its hand.

Escalation is the orchestrator's decision, taken from code-check verdicts and counters.
Agents answer. They never choose what happens next.

## 1.5 Three-valued logic, and why FALSE still needs a human

`C4` returns `TRUE`, `FALSE` or `UNKNOWN`. Two-valued logic forces a guess whenever the
answer is unknown, and the guess arrives unlabelled.

`UNKNOWN` splits by cause, and the two causes need completely different handling:

- **missing data** — the predicate needs a profile field the bank has not supplied.
  No model can fix this. Ask one targeted question, fill the field, re-evaluate.
- **ambiguous wording** — the clause genuinely reads two ways. This is the only case the
  debate agents exist for.

And `FALSE` — deciding an obligation does **not** apply — still goes to a human. The
regulator can ask the bank to defend that call. Silently dropping obligations is the one
failure a bank cannot explain afterwards.

## 1.6 The third comparison

Layer 5 makes three comparisons. Most systems make two.

| Comparison | Gap means |
|---|---|
| circular vs policy | the policy needs redrafting |
| circular vs rule | the rule needs changing |
| **policy vs rule** | **drift** — the policy reads correct, the system behaves otherwise |

Drift is the one nobody is looking for, because the policy document passes review every
year while the rule quietly diverged three releases ago. Make sure your diff reports it as
its own category, and make sure the dashboard shows it that way. It is the single most
interesting output your half produces.

## 1.7 Code finds the difference, the model explains it

The order matters. `C5` — deterministic code — produces the structural diff: this
threshold moved, this condition is absent, this exception exists on one side only. Then
`A6` reads what C5 found and explains what it means for which borrowers.

Reverse that order and you get a model confidently reporting a change that did not happen.
Never let a model be the thing that detects a difference between two numbers.

## 1.8 Two human decisions, not one

Gate 1 is **two** decisions by the same person:

1. Are these findings correct?
2. Should work begin on changing live rules?

Agreeing that a circular applies is not agreeing to change production this quarter. A
system that bundles them pushes people into approving deployment work in order to
acknowledge a regulatory fact. Keep them separate in the UI and in the data model.

---

# PART 2 — TECHNICAL. Stack, models, structure.

## 2.1 Stack

| Purpose | Library | Version | Note |
|---|---|---|---|
| Python | — | **3.11** | pin it |
| Models | `pydantic` | ≥ 2.6 | v2 syntax |
| LLM client | `standard chat API` | ≥ 1.30 | Service B is standard chat-API-compatible |
| Embeddings | `sentence-transformers` or Local service | | **local**, see 2.3 |
| Vector + keyword | `sqlite-vec` (hackathon) → `pgvector` + `tsvector` | | one store, not two |
| DB | `sqlalchemy` | ≥ 2.0 | |
| Retry | `tenacity` | | backoff on 429 and 5xx |
| Dashboard | `streamlit` | ≥ 1.35 | fastest path to PDF highlighting |
| PDF render in UI | `pymupdf` | | already a dependency |
| Tests | `pytest`, `pytest-asyncio` | | |
| Lint | `ruff` | | |

```bash
pip install "pydantic>=2.6" pydantic-settings "chat-api>=1.30" tenacity \
            "sqlalchemy>=2.0" streamlit pymupdf sentence-transformers \
            pytest pytest-asyncio ruff
```

## 2.2 Service B — what is actually true

- standard chat-API-compatible endpoint: `https://service-b.example/v1`
- Free, no card. An Service B Developer Program account and phone verification.
- Credits were replaced by **rate limits: about 40 requests per minute,
  account-wide — not per model.** Using six models does not give you six times the
  throughput.
- Service B does not publish a stable per-model table; staff say limits vary by model and
  traffic. **Measure your own key.**
- The free tier is **evaluation-only** in its terms. Fine for the hackathon, cannot ship
  to a bank. Say this yourself in the pitch — it reads as rigour, and the honest answer is
  that the same Service B containers run on-prem in production.

Two things to do **during setup**, not when you first need them:

1. Get a key and make one real chat call. A new key can list models and still 404 on chat.
2. Copy the exact model IDs from service-b.example. IDs get deprecated; never type one
   from memory.

## 2.3 The model roster — four, not forty

| Slot | Family | Why |
|---|---|---|
| **A1 Extractor** | model-k V3.2 | strongest structured extraction |
| **A2 Blind Verifier** | model-f K2.5 or model-m | **different family from A1** — the whole point |
| **A5 Adjudicator** | model-k R1 | a reasoning model, for judging a debate |
| **A3 / A4 / A6** | one mid model, e.g. model-l 4 | three forgiving roles share one slot |
| Embeddings | `embedding-model-a` **local** | thousands of calls, and bank policy text must not leave |

Four slots. More models means more prompt tuning, more gold-set scoring, more deprecation
surface, and — because the limit is account-wide — no extra throughput.

Use the catalogue's breadth to **choose**, not to run everything. Score candidates against
the gold set, pick a winner per slot, freeze it.

```toml
# config/models.toml
[a1]
provider = "service-b"
model = "<exact-id-from-catalog>"
fallback = "<different-exact-id>"
temperature = 0.0

[a2]
provider = "service-b"
model = "<different-family-exact-id>"
fallback = "<another-id>"
temperature = 0.0
```

Every slot has a fallback. A deprecated ID on demo day is otherwise fatal.

`temperature = 0.0` everywhere. You want reproducibility, not creativity.

## 2.4 Your file tree

```
src/
├── knowledge/                    LAYER 0
│   ├── profile.py                BankProfile, typed + versioned
│   ├── index.py                  hybrid index: embeddings + keyword
│   ├── embed.py                  local embedding model
│   └── loader.py                 loads policies via Susai's docintel.api
│
├── agents/                       A1–A6
│   ├── base.py                   Agent protocol, LLM client, retries, cache
│   ├── client.py                 standard chat-API-compatible client, Service B + Local service
│   ├── prompts/                  one .md per agent — prompts live in files, not code
│   │   ├── a1_extractor.md
│   │   ├── a2_blind_verifier.md
│   │   ├── a3_advocate.md
│   │   ├── a4_challenger.md
│   │   ├── a5_adjudicator.md
│   │   └── a6_gap_analyst.md
│   ├── a1_extractor.py
│   ├── a2_verifier.py
│   ├── a3_advocate.py
│   ├── a4_challenger.py
│   ├── a5_adjudicator.py
│   └── a6_gap_analyst.py
│
├── checks/                       C1, C3, C4, C5   (C2 is Susai's)
│   ├── c1_grounding.py
│   ├── c3_comparator.py
│   ├── c4_applicability.py
│   └── c5_diff.py
│
├── orchestrator/
│   ├── envelope.py               Envelope, Response
│   ├── broker.py                 ContextBroker — enforces context_scope
│   ├── machine.py                the pipeline state machine
│   ├── escalation.py             the ladder
│   ├── queue.py                  span queue + idempotency
│   └── watchdog.py               stuck-span detection
│
├── audit/
│   └── c6.py                     append-only, hash-chained log
│
├── report/
│   ├── risk.py                   risk scoring
│   └── findings.py               assembles what the dashboard shows
│
└── ui/
    └── app.py                    Streamlit dashboard
```

---

# PART 3 — IMPLEMENTATION. Step by step.

---

## B1 · Model client, cache, and the key test

**Branch:** `track-b/client` · **Files:** `src/agents/client.py`, `src/agents/base.py`

```python
class LLMClient:
    def __init__(self, slot: str, config: ModelConfig): ...
    def complete(self, system: str, user: str, *, schema: type[BaseModel] | None = None,
                 idempotency_key: str | None = None) -> tuple[BaseModel | str, Usage]:
        """Calls the slot's model. On 429 or 5xx: tenacity backoff, then the fallback
        model. On schema violation: one retry with the validation error appended.
        Caches on sha256(slot + model + system + user) when LLM_CACHE=1."""
```

Build in this order, and do **not** skip the cache:

- ☐ `.env` with `SERVICE_B_API_KEY`, `SERVICE_B_BASE_URL`
- ☐ one real chat call to each of the four slots — **prove the key works today**
- ☐ tenacity retry: 3 attempts, exponential, on 429 / 5xx / timeout
- ☐ fallback model on final failure
- ☐ disk cache keyed by prompt hash, on by default
- ☐ a rate limiter: a token bucket at ~35 RPM account-wide, below the 40 ceiling

The cache is what makes your demo survive a bad network. The rate limiter is what stops
your pipeline from hitting 429 halfway through a 60-call run and looking broken.

**Acceptance:** a script that calls all four slots and prints the model id, latency and
token usage for each. Commit its output in your PR so the team sees the key works.

---

## B2 · Envelope, broker, audit

**Branch:** `track-b/orchestrator-core`

```python
# src/orchestrator/envelope.py
class Envelope(BaseModel):
    trace_id: str                 # one circular, whole journey
    span_id: str
    parent_span: str | None
    from_: str = Field(alias="from")
    to: str
    role: str
    schema_name: str              # "obligation_extract/v1"
    context_scope: list[str]      # ★ what this agent is ALLOWED to see
    payload: dict
    constraints: dict             # temperature, max_tokens, retry_index
    idempotency_key: str
    created_at: datetime

class Response(BaseModel):
    envelope_id: str
    status: Literal["ok", "schema_error", "agent_error", "timeout"]
    payload: dict | None
    usage: Usage | None
    error: str | None
```

```python
# src/orchestrator/broker.py
class ContextBroker:
    def assemble(self, scope: list[str], registry: ClauseRegistry,
                 state: PipelineState) -> dict:
        """Build the payload an agent is allowed to see. Raises ScopeViolation if a
        scope token would expose another agent's output where it must not."""
```

`context_scope` is the security field, and it does two opposite jobs with one mechanism:

| Agent | scope | Effect |
|---|---|---|
| A1 | `["clauses:raw"]` | source text only |
| A2 | `["context_pack:<id>"]` | **cannot reach A1's output** |
| A4 | `["clauses:raw", "span:<a3_span>"]` | sees A3's argument — intentional |
| A5 | `["clauses:raw", "span:<a3>", "span:<a4>"]` | sees both |

The broker enforces it. Not a prompt instruction, not a convention — code that raises.

```python
# src/audit/c6.py
class AuditLog:
    def append(self, event: AuditEvent) -> str:
        """Writes with prev_event_hash = the last event's hash. Returns this hash."""
    def verify_chain(self) -> bool: ...
```

Revoke `UPDATE` and `DELETE` on the audit table at the database. Application-level
discipline is not an audit control; a grant is.

**Acceptance:**
- ☐ asking the broker for A2's payload with a scope that includes an A1 span raises
  `ScopeViolation`
- ☐ append 100 events, tamper with one row directly in SQL, `verify_chain()` returns False

---

## B3 · A1 Extractor and C1 quote grounding

**Branch:** `track-b/a1-c1` · **This is the first thing that produces real value.**

```python
# src/agents/a1_extractor.py
class ExtractedObligation(BaseModel):
    quote: str                  # EXACT verbatim, from the clause
    clause_id: str
    subject: str
    action: Literal["require", "prohibit", "permit", "report", "disclose"]
    condition: str | None
    threshold: ThresholdSpec | None
    exceptions: list[str]
    effective_date: date | None

class A1Extractor:
    def run(self, clauses: list[Clause]) -> list[ExtractedObligation]: ...
```

Prompt rules for `prompts/a1_extractor.md`:

- the `quote` must be copied character for character; say so, and say it will be checked
- one obligation per distinct requirement, not one per paragraph
- `threshold` carries value, unit and comparator separately — never a sentence
- return `[]` rather than inventing an obligation when a clause imposes none
- JSON only, no prose, no markdown fences

```python
# src/checks/c1_grounding.py
class GroundingResult(BaseModel):
    grounded: bool
    clause_id: str | None
    char_offset: int | None
    reason: str

def ground(quote: str, registry: ClauseRegistry) -> GroundingResult:
    hits = registry.find_quote(quote)     # Susai's function
    ...
```

**C1 has no retry.** A quote that is not in the source means the model fabricated it;
asking again produces a different fabrication. Reject, log, move on.

Use Susai's `find_quote()`. Do not write your own matcher, and above all do not add fuzzy
matching to "improve the pass rate" — the pass rate is supposed to be low when the model
paraphrases. That is the check working.

**Acceptance:**
- ☐ run A1 over `tests/fixtures/registries/rbi_prepayment_charges.registry.json`
- ☐ at least one obligation grounds
- ☐ a hand-made obligation with a paraphrased quote is **rejected**
- ☐ rejections are stored with their reason, not discarded

---

## B4 · A2 Blind Verifier and C3 comparator

**Branch:** `track-b/a2-c3`

```python
# src/agents/a2_verifier.py
class A2BlindVerifier:
    def run(self, pack: ContextPack) -> list[ExtractedObligation]: ...
```

It takes a `ContextPack`. It does not take A1's output, and there is no parameter through
which it could. Write its prompt from scratch — do not copy A1's.

```python
# src/checks/c3_comparator.py
class ComparisonResult(BaseModel):
    agree: bool
    matched: list[tuple[int, int]]
    only_in_a1: list[int]
    only_in_a2: list[int]
    field_conflicts: list[FieldConflict]

def compare(a1: list[ExtractedObligation], a2: list[ExtractedObligation]) -> ComparisonResult: ...
```

Normalise before comparing, and only these:

- amounts to a canonical unit — `₹20 lakh` → `2000000`, handling `1,00,000` grouping
- percentages to a float
- dates to ISO
- whitespace and case **in the structured fields only**, never in the quote

Match obligations across the two sets by `(clause_id, action, subject)` similarity, then
compare fields. Two obligations that agree on substance but differ in wording agree.

**Acceptance:**
- ☐ identical inputs → `agree is True`
- ☐ `₹20 lakh` vs `₹20,00,000` → agree
- ☐ `₹20 lakh` vs `₹25 lakh` → a `field_conflict` on threshold
- ☐ an obligation present in one set only → `only_in_a1` / `only_in_a2`

---

## B5 · The maker-checker loop and escalation

**Branch:** `track-b/escalation` · **Files:** `src/orchestrator/machine.py`, `escalation.py`

```
1. agent call fails (timeout / 5xx / 429)
       → tenacity 3x → fallback model → still failing → span BLOCKED, human queue
2. output fails schema validation
       → reject at the boundary → 1 retry with the error appended → human queue
3. C1 grounding fails
       → NO retry. Reject the obligation. Log the reason.
4. C3 disagreement
       → retry, feeding the disagreement to BOTH agents
       → ceiling of 2 retries
       → human queue with both answers side by side
5. C4 returns UNKNOWN
       → missing data  → one targeted question to Compliance
       → ambiguous     → debate
6. confidence below floor (OCR source, scanned document)
       → never auto-passes; human verification mandatory
```

```python
# src/orchestrator/escalation.py
class Escalation(BaseModel):
    span_id: str
    trace_id: str
    kind: Literal["technical", "schema", "disagreement", "unknown_data",
                  "ambiguous", "low_confidence"]
    question: str                  # ONE sentence: what must the human decide
    evidence: EvidenceBundle       # quote, page, bbox, both answers, retry history
    blocking: list[str]            # what cannot proceed until this is answered
    deadline: date | None          # from the obligation's effective_date
    created_at: datetime
```

A human work item must be answerable in two minutes. `"Agent A2 failed"` is not a work
item. The one-sentence question plus the evidence bundle is.

Also build, because a queue nobody watches is worse than no queue:

- ☐ **watchdog** — a span `IN_PROGRESS` beyond N minutes becomes `BLOCKED` with an alert.
  A crashed orchestrator must not leave work silently stuck.
- ☐ **SLA on the queue**, driven by the obligation's effective date:
  `-14 days` notify owner · `-7` escalate · `-2` RED on the report · past → exception record

**Acceptance:**
- ☐ a stub agent that always 500s ends as `BLOCKED` after fallback, with a readable reason
- ☐ a forced C3 disagreement escalates after exactly 2 retries, not 1 and not 3
- ☐ the escalation carries quote, page, bbox and both answers
- ☐ a span frozen mid-flight is caught by the watchdog

---

## B6 · Layer 0 — profile and hybrid index

**Branch:** `track-b/knowledge`

```python
# src/knowledge/profile.py
class ProfileField(BaseModel):
    field: str
    value: str | int | float | bool
    type: Literal["string", "number", "boolean", "date", "enum"]
    as_of: date
    source: str
    version: int

class BankProfile(BaseModel):
    fields: dict[str, ProfileField]
    def get(self, name: str, as_of: date | None = None) -> ProfileField | None: ...
```

Typed and versioned, so an applicability decision made in March can be replayed against
the facts as they stood in March. `asset_size_crore > 5000` is a predicate a machine
evaluates and an auditor reads. A paragraph describing the bank is neither.

```python
# src/knowledge/loader.py
from src.docintel.api import process_document       # ← Susai's seam, the only import

def load_policy(pdf_path: str) -> tuple[DocumentRecord, ClauseRegistry]:
    return process_document(pdf_path, DocType.POLICY)
```

Bank policies go through Susai's Layer 2 — a policy PDF is just as likely to hold a
scanned annexure as a circular is. This also forces you two to integrate early, which is
the point.

```python
# src/knowledge/index.py
class HybridIndex:
    def add(self, registry: ClauseRegistry, kind: DocType) -> None: ...
    def search(self, query: str, k: int = 10, kind: DocType | None = None) -> list[SearchHit]: ...
```

Keyword and vector over the same store, fused by reciprocal rank. Keyword catches exact
terms like *collateral*; vector catches paraphrase. You need both and you need them in one
store, not two services.

**Embeddings run locally.** Thousands of chunks at 40 RPM is impossible, and bank policy
text must not leave the machine. `embedding-model-a` via sentence-transformers or Local service.

**Acceptance:** index the KVB registry, search `"collateral free loan limit"`, assert
paragraph 9(c) is in the top 3.

---

## B7 · C4 applicability and the debate

**Branch:** `track-b/c4-debate`

```python
# src/checks/c4_applicability.py
class Predicate(BaseModel):
    expression: str               # "borrower_class == 'MSE' and purpose == 'business'"
    fields: list[str]

class Applicability(BaseModel):
    value: Literal["TRUE", "FALSE", "UNKNOWN"]
    reason: str
    missing_fields: list[str]
    evaluated_with: dict[str, object]   # the profile values actually used

def evaluate(pred: Predicate, profile: BankProfile) -> Applicability: ...
```

Evaluate with a **restricted** evaluator — `ast.literal_eval` over a parsed tree, or a
tiny expression interpreter. Never `eval()`. A predicate string originates from a model
reading a document fetched from the internet; treating it as code to execute is a
straight path to arbitrary execution.

Any field missing → `UNKNOWN` with `missing_fields` filled. Never default a missing field
to False; that silently drops obligations.

```python
# src/agents/a5_adjudicator.py
class DebateResult(BaseModel):
    ruling: Literal["applies", "does_not_apply", "cannot_determine"]
    reasoning: str
    advocate_argument: str
    challenger_argument: str
    confidence: float
```

Debate triggers: ambiguous wording, **or** a high-impact obligation, **or** one with many
exceptions — regardless of what C4 returned. Store both arguments and the ruling. The
reviewer should see the disagreement, not a verdict that looks more confident than the
evidence.

**A5's ruling is a recommendation. It never replaces the human decision at gate 1.**

**Low-confidence rule (this is where Susai's work reaches you):** if any clause behind an
obligation has `has_ocr == True`, or the document has `is_scanned_doc == True`, the
obligation can never auto-pass. Mandatory human verification. Enforce it in code, in the
gate — not as a note in the UI.

**Acceptance:**
- ☐ a predicate needing an absent field → `UNKNOWN` with that field named
- ☐ `evaluate()` on `"__import__('os').system('ls')"` raises, does not execute
- ☐ an obligation from an OCR clause cannot reach the auto-pass path

---

## B8 · C5 diff and A6 gap analyst

**Branch:** `track-b/c5-a6`

```python
# src/checks/c5_diff.py
class NormalisedForm(BaseModel):
    subject: str
    condition: str | None
    threshold: ThresholdSpec | None
    action: str
    exceptions: list[str]
    effective_date: date | None

class Difference(BaseModel):
    field: str
    left: object
    right: object
    kind: Literal["threshold_moved", "condition_absent", "exception_missing",
                  "action_differs", "date_differs"]

class DiffReport(BaseModel):
    circular_vs_policy: list[Difference]
    circular_vs_rule: list[Difference]
    policy_vs_rule: list[Difference]       # ← DRIFT. Its own category.
```

Everything is projected onto `NormalisedForm` first. Comparing a legal sentence against a
DSL rule is impossible until both are in the same shape.

`A6` then reads `DiffReport` and explains the meaning — not that `₹20 lakh` became
`₹25 lakh`, but which borrowers that moves and what the bank has to change.

```python
# the Layer 5 output
class ChangeIntent(BaseModel):
    intent_id: str
    obligation_id: str
    gap_type: str
    target: dict                 # {"kind": "rule", "id": ..., "version": ...}
    current_state: str
    required_state: str
    direction: str
    evidence: list[str]          # obligation id, policy clause id, rule version
    risk_score: int
```

**Not executable.** Phase 2 turns it into DSL; Layer 5 states what must change and why.

**Acceptance:**
- ☐ a synthetic policy/rule pair with a moved threshold yields a `threshold_moved` in
  `policy_vs_rule`
- ☐ drift is reported separately from the other two comparisons everywhere

---

## B9 · Layer 6 — risk, dashboard, the two decisions

**Branch:** `track-b/report-ui` · **This is what the judges actually see. Give it more time than you think it needs.**

```python
# src/report/risk.py
def score(ob: Obligation, diff: DiffReport, record: DocumentRecord) -> int:
    """0-100 from: penalty exposure, customers affected, days to deadline, size of gap."""
```

The Streamlit dashboard, in priority order:

1. **A findings list**, sorted by risk.
2. **Click a finding → the PDF page renders with the quote highlighted at its bbox.**
   This single interaction is the pitch. Build it before anything else cosmetic.
   `page.get_pixmap(clip=bbox)` plus a drawn rectangle, or `page.add_highlight_annot`.
3. Beside each finding: source `native`/`ocr`, confidence, how it was verified, the
   predicate with the profile values used, and the debate transcript where one ran.
4. **Decision 1** — accept the findings. **Decision 2** — authorise Phase 2. Two separate
   buttons, two separate records, never one.
5. Correction routing — a correction records *which component was wrong* and becomes a
   gold-set case.

Nothing is shown as a bare conclusion. If a reviewer cannot get from a finding to a line
in a PDF in two clicks, the finding is not reviewable and the product claim is empty.

**Acceptance:**
- ☐ clicking a finding highlights the right lines on the right page
- ☐ the two decisions write two separate audit events
- ☐ a correction creates a new obligation version **and** a gold-set entry

---

## B10 · Gold set, mutation tests, scoreboard

**Branch:** `track-b/eval`

```python
# tests/eval/run.py
def score_extraction(gold: list[Obligation], got: list[Obligation]) -> Metrics:
    """precision, recall, F1 on obligations; exact-match rate on thresholds"""
```

- ☐ `tests/fixtures/gold/obligations.jsonl` — 10 to 15 hand-verified obligations
- ☐ **mutation tests**: corrupt a fixture — move a threshold, delete an exception, swap
  *shall* for *may* — and assert the pipeline notices. This tests your checks, which is
  more valuable than testing your models.
- ☐ a scoreboard: per-component scores across runs, so a prompt change that helps A1 and
  quietly breaks C3 is caught before the demo
- ☐ every human correction from Layer 6 is appended to the gold set

The mutation tests are the part that impresses a technical judge. Anyone can show an
accuracy number; showing that you deliberately break the input and your checks catch it is
a different class of answer.

---

## B11 · Hardening and the demo

**Branch:** `track-b/harden`

- ☐ pre-run the whole demo document ahead of the presentation; the LLM cache must be warm
- ☐ with `LLM_CACHE=1` and a warm cache, the demo runs with the network unplugged — test
  that literally
- ☐ every slot's fallback model tested by forcing the primary to fail
- ☐ `docs/track-b.md` — what was built, model choices and why, known weaknesses
- ☐ Phases 2–6: **designed, not built.** Have the answer ready: shadow mode, the 5/25/100
  ramp, the abort thresholds, the rollback contract. Point at `Architecture_v4.pdf`.
  Claiming they are implemented when they are not is the one answer that loses the room.

---

# PART 4 — RULES, TRAPS, AND WHAT NOT TO DO

## Do not

| Don't | Because |
|---|---|
| Use the same model for A1 and A2 | They make the same mistake and C3 says "agree" |
| Let A2 see anything A1 produced | Maker-checker becomes theatre |
| Put `needs_human` in a prompt | A model that can escalate can also decline to |
| Retry after a C1 failure | You get a different fabricated quote |
| Add fuzzy matching to grounding | The low pass rate is the check working |
| Use `eval()` for predicates | The string came from a document off the internet |
| Default a missing profile field to False | It silently drops obligations |
| Let a model detect a numeric difference | Code diffs; the model explains |
| Bundle the two gate-1 decisions | They are different questions |
| Adopt LangGraph / CrewAI / AutoGen | Your pipeline is deterministic; a 200-line state machine you can explain beats a framework you cannot |
| Import from `src/ingestion/` or `src/docintel/` except `api.py` | That is the seam |

## Numbers to remember

| | |
|---|---|
| Service B free tier | ~40 RPM **account-wide** |
| Your rate limiter | ~35 RPM, below the ceiling |
| Model slots | 4 |
| C3 retry ceiling | 2, then human |
| C1 retries | 0 |
| OCR confidence floor | obligations below it never auto-pass |
| Temperature | 0.0, every slot |
| Gold set | 10–15 obligations minimum |

## When you are stuck

1. Write the failing test first.
2. Check the acceptance criterion above — the expected behaviour is probably written.
3. If the contract is wrong, do not work around it. Issue → agree with Susai → PR
   `INTERFACE_CONTRACT.md`.
4. Blocked on Susai's registry? Use the hand-written fixture. That is what it is for.
   Never stop working because the other track is not ready.
