# Project overview — read this first

**Virtusa Jatayu Season 6 · Use case 2 · Regulatory Circular to Live Rule Engine**
**Team: Green Sync Innovators**
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

---

## What the system does, in one paragraph

RBI publishes a circular. The system reads it, works out which obligations in it actually
apply to this bank, checks each obligation against the bank's own policy documents and
against the IF-THEN rules its systems run today, and reports every gap with the exact
sentence of the circular that proves it. A compliance officer reviews that report and
decides. Only after they authorise it does the system draft a rule change, backtest it
against a year of real decisions, send it for three sign-offs, run it in shadow mode on
live traffic, and then roll it out at 5%, 25% and 100% with one-action rollback at every
step.

---

## The design principle

> **AI interprets, code verifies, humans authorise.**

A language model is good at reading a clause and saying what it means. It is not reliably
good at being correct about a number. So:

- the **model** produces a claim, always with an exact verbatim quote
- **code** checks the quote really exists in the source, character for character
- a **human** signs before anything touches production

Every design decision in this project follows from that sentence. When you are unsure how
to build something, ask which of the three it is, and build it accordingly.

---

## Three objects, and how they relate

| Object | What it is | Who owns it |
|---|---|---|
| **Circular** | What the regulator says the bank must do | RBI. Read-only. |
| **Policy** | How the bank says it will do it | The bank. A document. |
| **Rule** | The IF-THEN DSL the engine actually runs | The bank. Executable. |

Three comparisons matter, and the third is the one most systems never make:

1. circular vs policy → the policy needs redrafting
2. circular vs rule → the rule needs changing
3. **policy vs rule → drift.** The policy reads correct. The system behaves otherwise.
   Nobody is looking for this, because the document passes review every year.

---

## The seven layers and six phases

```
Layer 0   Bank knowledge base        profile, policies, rules, transaction history
Layer 1   Intake                     RSS discovery → validate → hash → resolve
Layer 2   Document intelligence      page router → OCR cascade → bbox provenance
Layer 3   Obligation extraction      A1 + C1 + A2 + C3, maker-checker
Layer 4   Applicability              C4 three-valued, A3/A4/A5 debate
Layer 5   Gap analysis               C5 diff + A6, three comparisons
Layer 6   Report                     risk score, dashboard, GATE 1
─────────────────────────────────────────────────────────────────────────
Phase 2   Rule authoring             change intent → draft DSL
Phase 3   Backtest and impact        12-month replay
Phase 4   Validation and approval    GATE 2: Compliance + Risk + IT
Phase 5   Shadow deployment          live traffic, acts on nothing
Phase 6   Controlled rollout         5% → 25% → 100%, rollback at any step
─────────────────────────────────────────────────────────────────────────
Layer 7   Cross-cutting              C6 audit, agent comms, guardrails, evaluation
```

See `diagrams/png/1_overview.png` for the picture, and `Architecture_v4.pdf` for the
full written version of every layer and phase.

---

## Six agents and six code checks

| | What it does |
|---|---|
| **A1** Extractor | Reads clauses, produces obligations with exact quotes |
| **A2** Blind Verifier | Reads the same clauses through a Context Pack, never sees A1's output |
| **A3** Advocate | Argues an ambiguous obligation does apply |
| **A4** Challenger | Argues it does not |
| **A5** Adjudicator | Rules between them, with reasons. A recommendation, never a decision |
| **A6** Gap Analyst | Explains what a structural difference actually means |
| **C1** Quote grounding | Is the quote in the source, character for character? |
| **C2** Number double-read | Numbers, dates, %, thresholds verified by two engines |
| **C3** Comparator | Normalises A1 and A2 output and diffs them |
| **C4** Applicability | Three-valued predicate evaluation over the typed bank profile |
| **C5** Structured diff | circular vs policy vs rule, field by field |
| **C6** Audit log | Append-only, hash-chained, signed |

**Agents never decide to escalate.** The orchestrator decides, from check verdicts and
counters. A model's self-reported confidence is not evidence.

---

## How the work is split

| | **Track A — Susai** | **Track B — Maadu** |
|---|---|---|
| Scope | Layers 1 and 2 | Layers 0, 3, 4, 5, 6 and the orchestrator |
| In plain words | Get the PDF, get the text out of it correctly, with provenance | Understand the text, decide, compare, report |
| Folders | `src/ingestion/`, `src/docintel/` | `src/knowledge/`, `src/agents/`, `src/checks/`, `src/orchestrator/`, `src/audit/`, `src/report/`, `src/ui/` |
| Produces | `ClauseRegistry`, `ContextPack`, `DocumentRecord` | `Obligation`, `ChangeIntent`, the dashboard |
| Hardest part | Page 25 of the KVB policy: a table that is an image | Making A1 and A2 genuinely independent |

The seam between them is `INTERFACE_CONTRACT.md`. **Read it before you write any code.**

---

## Decisions already made — do not re-litigate these

| Decision | Why |
|---|---|
| Circulars come from RBI only | A bank website is not a source of regulation |
| RSS feed, not a crawler | The feed carries the circular number and date, and has no CAPTCHA |
| Rule DSL, never generated application code | A DSL rule can be diffed, backtested and rolled back as data |
| Region-level OCR decision, not page-level | One rule handles scans, table images, logos and mixed pages |
| Text quality is checked **before** image size | A bad existing text layer fails silently; everything else fails loudly |
| A1 and A2 must be different model families | Same model twice makes the same mistake twice |
| Embeddings run locally | Thousands of calls, and bank policy text must not leave |
| Two separate human decisions at gate 1 | Agreeing a circular applies is not agreeing to change production |

---

## Known gotchas, already paid for

| Gotcha | What to do |
|---|---|
| The image table in the KVB policy is on **page 25**, not page 24 | Page 24's ZED table extracts as native text fine |
| A bare `%%` line breaks the mermaid parser | Keep at least one character after `%%` |
| Service B free tier is **~40 RPM account-wide**, not per model | More models does not buy more throughput |
| A new Service B key can list models but 404 on chat calls | Prove your key with a real chat call at setup, not when you need it |
| Service B model IDs get deprecated | Copy the exact id from service-b.example, never from memory |
| The RBI site has shown a CAPTCHA | Pre-download the demo PDFs; manual upload is a first-class path |
| `pip install` on some Linux setups needs `--break-system-packages` | Use a venv instead and the problem disappears |

---

## What the demo has to show

In order of how much it convinces a judge:

1. A real RBI circular goes in, a gap report comes out, and **clicking a finding
   highlights the exact sentence in the PDF**. This is the whole pitch.
2. The maker-checker catching a disagreement, and what the reviewer sees.
3. The page router showing that only a fraction of pages needed OCR, and page 25's image
   table coming out as real rows.
4. The backtest showing which real decisions change.
5. Shadow mode and the rollout ramp, **explained from the architecture** — these do not
   need to be running.

Saying "phases 4 to 6 are designed, here is the contract, we did not build them in the
time we had" is a strong answer. Claiming they are built when they are not is the one answer
that loses the room.

---

## Files in this handoff

| File | What it is |
|---|---|
| `PROJECT_OVERVIEW.md` | This file |
| `INTERFACE_CONTRACT.md` | **The seam between the two tracks. Read before coding.** |
| `REPO_GUIDE.md` | Folders you own, branches, commits, order of work |
| `PROMPT_<yourname>.md` | Your full implementation prompt, step by step |
| `PROGRESS_<yourname>.md` | Your checklist: every file, class and function, in order |
| `PROMPT_SETUP.md` | First-time setup, both tracks. Do this before anything else |
| `PROMPT_INTEGRATION.md` | Joining the two halves. Maadu runs it; both read it |
| `Architecture_v4.pdf` | The full architecture, all layers and phases, 28 pages |
| `Architecture_v4.docx` | The same, editable |
| `architecture_v4.mermaid` | Five diagrams as source |
| `diagrams/png/` | The five diagrams as images |
| `diagrams/svg/` | The same, vector |

Read order: this file → `INTERFACE_CONTRACT.md` → `PROMPT_<yourname>.md` → start
ticking `PROGRESS_<yourname>.md`.
