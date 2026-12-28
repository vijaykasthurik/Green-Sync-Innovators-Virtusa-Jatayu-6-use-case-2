# VINCARA OS

### Regulatory Circular to Live Rule Engine

**Circular in. Verified rule out.**

| | |
|---|---|
| **Project** | VINCARA OS |
| **Team** | **Green Sync Innovators** |
| **Competition** | Virtusa Jatayu Season 6 |
| **Use case** | Use Case 2: Regulatory Circular to Live Rule Engine |
| **Live site** | [Open VINCARA OS](https://vincara-api-rm3caiqrqa-as.a.run.app) |
| **Agent card (A2A)** | [/.well-known/agent-card.json](https://vincara-api-rm3caiqrqa-as.a.run.app/.well-known/agent-card.json) |

<!-- LINKS:START -->
## Presentation and document

| Item | Link |
|---|---|
| Presentation (PPT) | [Open the presentation](https://docs.google.com/presentation/d/1B6WMhlvUKGKwDKPn3jpUEbPzDGY5fxYM/edit?slide=id.p1#slide=id.p1) |
| Project document (PDF) | [Open the PDF](https://drive.google.com/file/d/1W5O08b2crE6eNQiq351ZGqjz1ITFLJkc/view) |
<!-- LINKS:END -->

## Contents

- [What it does](#what-it-does)
- [Architecture diagram](#architecture-diagram)
- [Flow diagram](#flow-diagram)
- [Agents, checks and roles](#agents-checks-and-roles)
- [Technologies used](#technologies-used)
- [What makes it unique](#what-makes-it-unique)
- [Deployment](#deployment)
- [Run it locally](#run-it-locally)
- [Repository map](#repository-map)
- [Scope](#scope)
- [OCR engine and licence](#ocr-engine-and-licence)

## What it does

When a regulator publishes a circular, a bank must find out what changed, what its own policy must now say, and whether the rule running in its systems is still right. Today this is mostly manual reading and email.

VINCARA OS reads the circular, extracts each obligation with the exact sentence that proves it, and makes three comparisons:

1. Circular against bank policy
2. Circular against live rule
3. **Bank policy against live rule**, which finds silent drift between what the bank says and what its systems do

An accepted finding becomes a draft rule. The draft is tested on past decisions, signed by three people, tried silently, released in stages, and can be rolled back.

> **AI interprets. Code verifies. Humans authorise.**

## Architecture diagram

```mermaid
flowchart TB
    PEOPLE(["Bank staff in seven roles"])
    AGENT(["Outside AI agents"])

    subgraph UI["1. Interface"]
        WEB["Web app<br/>React and TypeScript"]
        A2A["Agent interface<br/>A2A, 14 skills"]
    end

    subgraph API["2. API and jobs"]
        REST["FastAPI<br/>sign-in, roles, live events"]
        JOBS["Supervisor and worker<br/>one process per analysis"]
    end

    subgraph AN["3. Analysis"]
        DOC["Document reading<br/>text layer or OCR for each page"]
        READ["Two blind readers<br/>A1 extracts, A2 verifies"]
        CHECK["Code checks<br/>C1 quote, C2 numbers, C3 agreement, C4 applicability"]
        DEBATE["Debate when unclear<br/>A3 for, A4 against, A5 recommends"]
        COMP["Three-way comparison, C5<br/>circular, policy and live rule"]
        GAP["Gap analysis, A6<br/>explains and drafts the change"]
    end

    subgraph LIFE["4. Rule lifecycle"]
        G1{{"Gate 1<br/>approver accepts findings"}}
        BT["Draft, backtest and impact"]
        G2{{"Gate 2<br/>Compliance, Risk and IT sign"}}
        ROLL["Shadow run, staged rollout,<br/>monitors and rollback"]
    end

    subgraph DATA["5. Data"]
        PG[("PostgreSQL and pgvector<br/>policies, rules, runs, accounts")]
        AUDIT[("Hash-chained audit, C6")]
        FILES[("Uploaded PDFs")]
    end

    LLM["Cloud language and<br/>embedding models"]

    PEOPLE --> WEB
    AGENT --> A2A
    WEB --> REST
    A2A --> REST
    REST --> JOBS
    JOBS --> DOC
    DOC --> READ
    READ --> CHECK
    CHECK -- "clear" --> COMP
    CHECK -- "unclear" --> DEBATE
    DEBATE --> COMP
    COMP --> GAP
    GAP --> G1
    G1 --> BT
    BT --> G2
    G2 --> ROLL
    READ -.-> LLM
    ROLL --> PG
    ROLL --> AUDIT
    REST --> FILES

    classDef person fill:#FFE8B3,stroke:#B7791F,color:#1A202C
    classDef code fill:#D5F0DD,stroke:#2F855A,color:#1A202C
    classDef agent fill:#E6DBFA,stroke:#6B46C1,color:#1A202C
    classDef store fill:#D3E6FA,stroke:#2B6CB0,color:#1A202C
    classDef outside fill:#EDF2F7,stroke:#4A5568,color:#1A202C
    class PEOPLE,AGENT,G1,G2 person
    class WEB,A2A,REST,JOBS,DOC,CHECK,COMP,BT,ROLL code
    class READ,DEBATE,GAP agent
    class PG,AUDIT,FILES store
    class LLM outside
```

**Colours:** green is code, purple is an AI agent, yellow is a person, blue is stored data, grey is an outside service. To keep the picture readable, only the main connections are drawn: every AI agent calls the cloud models, and the API and the analysis also use the database.

## Flow diagram

One circular, from upload to live rule.

```mermaid
flowchart TB
    S(["Analyst uploads a circular<br/>PDF or public link"]) --> V{"Valid PDF?"}
    V -- "no" --> X1["Refused, with the reason"]
    V -- "yes" --> R["Read each page<br/>text layer or OCR"]
    R --> C["Split into clauses<br/>with exact positions"]
    C --> A["A1 and A2 read the same clauses<br/>A2 never sees A1's answer"]
    A --> Q{"C1: is the quote<br/>in the source?"}
    Q -- "no" --> X2["Obligation rejected"]
    Q -- "yes" --> N["C2 reads the numbers again<br/>C3 compares A1 with A2"]
    N --> P{"C4: does it apply<br/>to this bank?"}
    P -- "clear" --> D["C5 compares circular,<br/>policy and live rule"]
    P -- "unclear or disputed" --> E["A3 and A4 argue<br/>A5 recommends"]
    E -- "settled" --> D
    E -- "still unclear" --> H["Sent to a person"]
    D --> G["A6 explains each gap<br/>and drafts the change"]
    G --> G1{"Gate 1: approver<br/>accepts the finding?"}
    G1 -- "no" --> X3["Closed, with the reason"]
    G1 -- "yes" --> DR["Draft rule<br/>new version, old one untouched"]
    DR --> B{"Backtest and impact<br/>on past decisions pass?"}
    B -- "no" --> DR
    B -- "yes" --> G2{"Gate 2: Compliance,<br/>Risk and IT all sign?"}
    G2 -- "no" --> DR
    G2 -- "yes" --> SH["Shadow run<br/>recorded, never applied"]
    SH --> U{"Enough traffic and no<br/>unexpected difference?"}
    U -- "no" --> W0["Release blocked,<br/>with the reason"]
    U -- "yes" --> RO["Rollout<br/>5, 25, 50, then 100 percent"]
    RO --> M{"Monitors green at<br/>each stage?"}
    M -- "yes" --> L(["Rule is live"])
    M -- "no" --> W["Rollout stops at this stage<br/>admin can roll back"]

    classDef person fill:#FFE8B3,stroke:#B7791F,color:#1A202C
    classDef code fill:#D5F0DD,stroke:#2F855A,color:#1A202C
    classDef agent fill:#E6DBFA,stroke:#6B46C1,color:#1A202C
    classDef stop fill:#FBD9D9,stroke:#C53030,color:#1A202C
    class S,G1,G2,H person
    class V,R,C,Q,N,P,D,DR,B,SH,U,RO,M,L code
    class A,E,G agent
    class X1,X2,X3,W,W0 stop
```

Rollback restores the previous version. An admin can do it at any stage, whatever state the checks are in. Every step is written to the audit record.

## Agents, checks and roles

| Agent | Job |
|---|---|
| A1 Extractor | Turns clauses into obligations, each with an exact quote |
| A2 Blind Verifier | Reads the same clauses without seeing A1's answer |
| A3 Advocate | Argues that the obligation applies |
| A4 Challenger | Argues that it does not apply |
| A5 Adjudicator | Recommends an outcome, but does not decide |
| A6 Gap Analyst | Explains each difference and drafts the change |

| Code check | Job |
|---|---|
| C1 Grounding | The quote must exist in the source document |
| C2 Number double-read | Reads every figure again with fixed patterns |
| C3 Comparator and coverage | Compares A1 with A2, and finds clauses that were passed over |
| C4 Applicability | Answers true, false or **unknown** |
| C5 Difference | Compares two sources field by field |
| C6 Audit | Append-only record, each event linked to the one before by a hash |

| Role | Can do |
|---|---|
| Analyst | Upload circulars, run analyses, confirm drafts, run backtests |
| Approver | Accept or reject findings, but never on an analysis they started |
| Compliance, Risk, IT | Each signs one part of Gate 2 |
| Admin | Manage policies and the rulebook, control rollout, roll back. Cannot sign Gate 2 |
| Viewer | Read only |

## Technologies used

| Area | Technology |
|---|---|
| Web app | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, Radix UI, Framer Motion, visx, ELK.js, PDF.js |
| Backend | Python 3.11, FastAPI, Uvicorn, Pydantic, SQLAlchemy, HTTPX, server-sent events |
| AI | Six agents with their own orchestrator, on cloud language models with an ordered fallback for each agent. The two readers are configured on different model families |
| Document reading | PyMuPDF, OpenCV, ONNX Runtime, ocria-nano, RapidOCR, docTR |
| Search | Keyword search and vector similarity, merged by reciprocal rank fusion |
| Database | PostgreSQL with pgvector. SQLite and local files when no database is set |
| Agent interface | A2A over JSON-RPC 2.0, with a public agent card |
| Security | Argon2 password hashing, role checks in the API, CSRF tokens, bearer token for agents |
| Hosting | Docker, Google Cloud Run, Cloud SQL, Cloud Build, Artifact Registry, Secret Manager, Cloud Storage |
| Testing | Pytest, Vitest, Testing Library, Playwright, axe-core, Ruff, ESLint, GitHub Actions |

## What makes it unique

| | What we do | Why it matters |
|---|---|---|
| **Policy against live rule** | A third comparison, between the bank's written policy and the rule its systems run | Both can look correct alone while they disagree. This finds the drift |
| **A blind second reader** | A2 reads the same clauses and never sees A1's answer | Agreement between two separate readings is evidence, not just confidence |
| **Every claim has its sentence** | A quote that is not in the source is rejected by code | An invented quote cannot reach a reviewer as a finding |
| **Unknown is an answer** | Applicability is true, false or unknown | A missing fact is never quietly turned into "does not apply" |
| **Comparison by code** | Circular, policy and rule are put in the same shape and compared field by field | The difference is calculated, not a model's opinion |
| **The backtest tests itself first** | It must reproduce the recorded decisions before it may score a draft | Broken test machinery cannot produce a confident number |
| **Shadow against prediction** | Shadow differences are compared with what the backtest predicted | An unexpected difference blocks the release |
| **Two gates, separate people** | Accepting a finding and changing a rule are different decisions. An admin cannot sign | No single person can take a change live |
| **Failure is never hidden** | "Could not compare" and "found nothing" are different results | An empty screen is not mistaken for good news |

## Deployment

```mermaid
flowchart LR
    GH["GitHub main"] --> CB["Cloud Build"]
    CB --> AR["Artifact Registry"]
    AR --> RUN["Cloud Run<br/>web app, API and worker"]
    USER(["Browser or AI agent"]) --> RUN
    RUN --> SQL[("Cloud SQL<br/>PostgreSQL and pgvector")]
    RUN --> GCS[("Cloud Storage<br/>file snapshots")]
    SEC["Secret Manager"] --> RUN
    RUN --> LLM["Cloud language and<br/>embedding models"]

    classDef code fill:#D5F0DD,stroke:#2F855A,color:#1A202C
    classDef store fill:#D3E6FA,stroke:#2B6CB0,color:#1A202C
    classDef outside fill:#EDF2F7,stroke:#4A5568,color:#1A202C
    classDef person fill:#FFE8B3,stroke:#B7791F,color:#1A202C
    class GH,CB,AR,RUN code
    class SQL,GCS store
    class SEC,LLM outside
    class USER person
```

A push to `main` builds and deploys the site, except when only `docs/` changes. A deployment restarts the service and stops any analysis in progress. See the [deployment guide](docs/deploy/cloud-run.md).

## Run it locally

You need Python 3.11 and Node.js 22. The commands are for Windows PowerShell.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,ocr,ocria,api,postgres]"
copy .env.example .env
```

Fill in the AI service keys in `.env`. Never commit this file. Then add the starting rules and start the API:

```powershell
python -m src.mockbank.seed --actor "setup"
$env:API_SECURE_COOKIES = "false"
python -m src.api.app
```

In a second terminal, start the web app and open http://localhost:5173:

```powershell
cd web
npm ci
npm run dev
```

- **Database:** without `DATABASE_URL` the app uses local files. To use PostgreSQL, see [docs/db/CONNECT.md](docs/db/CONNECT.md).
- **Demonstration accounts:** `python -m scripts.seed_demo_accounts` creates one account for each role. The defaults are public, so set the `VINCARA_PW_*` variables listed in `.env.example` before you run it.
- **Command line:** `python -m scripts.run_pipeline <pdf_path> --profile <profile.json>`
- **Tests:** `python -m pytest`, and `npm test` in the `web` folder.
- **More than one worker:** if `WEB_CONCURRENCY` or `UVICORN_WORKERS` is above 1, `API_SESSION_SECRET` must be set. The API refuses to start without it.
- **Production:** set `LLM_CACHE=0`. A cached answer can repeat an old disagreement between A1 and A2. Use `LLM_CACHE=1` only for offline tests and repeatable demos.

## Repository map

| Folder | Holds |
|---|---|
| `src/docintel` | PDF reading, OCR, tables and clauses |
| `src/agents`, `src/checks`, `src/orchestrator` | Agents, code checks and the order of work |
| `src/knowledge`, `src/rulebook`, `src/rules`, `src/store` | Policies, rulebook and versioned rules |
| `src/backtest`, `src/impact`, `src/gate2`, `src/shadow`, `src/rollout` | Rule lifecycle |
| `src/api` | Web API, jobs, sign-in and the agent interface |
| `web` | React web app |
| `db/postgres` | Database schema and migrations |
| `tests`, `e2e`, `evaluation` | Automatic tests and evaluation sets |
| `docs` | Guides, reports and [decision records](docs/adr) |

More reading: [repository guide](docs/REPO_GUIDE.md), [interface contract](docs/INTERFACE_CONTRACT.md), [A2A sample prompts](docs/a2a-sample-prompts.md), [project record](PROJECT_RECORD_UC2.md).

## Scope

This is a competition prototype. The bank profile, borrowers and decision history are synthetic, and the system is not connected to a real core banking system. RBI's website refuses automated downloads, so download RBI circulars in a browser and upload them.

## OCR engine and licence

- **Default:** `ocria-nano`, then RapidOCR as the fallback. The `ocria-nano` weights use a **modified Open RAIL-M licence**: free for research, personal use, and organisations under USD 2 million in revenue and funding. **A larger organisation needs a commercial licence.**
- **Apache-2.0 path:** set `OCR_BACKEND=rapidocr` to use only RapidOCR and docTR. No code change is needed.
- **Weights:** they are not in this repository. Run `lit models pull ocria-nano`. Without them the app falls back to RapidOCR and records the reason. See the [OCR engine report](docs/ocria-engine-report.md).

---

**Green Sync Innovators** | Virtusa Jatayu Season 6 | Use Case 2
