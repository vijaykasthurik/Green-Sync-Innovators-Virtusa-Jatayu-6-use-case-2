# Repo guide — how two people work in one repo without collisions

**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2
**Team:** Green Sync Innovators

---

## The one rule

**You only create and edit files inside the folders you own.**

If you need a change in the other person's folder, or in `src/contracts/`, you open a PR
and they review it. Nobody pushes to `main` directly.

This is not bureaucracy. Two people editing the same file in a four-day sprint produces
merge conflicts the night before the demo.

---

## Folder ownership

```
Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/
│
├── src/
│   ├── contracts/          SHARED   · PR + both approve · see INTERFACE_CONTRACT.md
│   │
│   ├── ingestion/          SUSAI    · Layer 1
│   ├── docintel/           SUSAI    · Layer 2
│   │
│   ├── knowledge/          MAADU    · Layer 0 index + bank profile
│   ├── agents/             MAADU    · A1–A6
│   ├── checks/             MAADU    · C1, C3, C4, C5  (C2 is Susai's, in docintel)
│   ├── orchestrator/       MAADU    · envelope, broker, state machine, escalation
│   ├── audit/              MAADU    · C6
│   ├── report/             MAADU    · Layer 6 risk scoring + dashboard data
│   └── ui/                 MAADU    · dashboard
│
├── tests/
│   ├── fixtures/           SUSAI fills pdfs/ + registries/ ; MAADU fills gold/
│   ├── test_ingestion/     SUSAI
│   ├── test_docintel/      SUSAI
│   ├── test_agents/        MAADU
│   ├── test_checks/        MAADU
│   └── test_orchestrator/  MAADU
│
├── docs/                   BOTH     · architecture, diagrams, this guide
├── scripts/                BOTH     · one-off runners, prefix with your name
├── config/                 BOTH     · settings.toml, models.toml
├── .env.example            BOTH
├── pyproject.toml          BOTH     · adding a dependency = a PR, say why
└── README.md               VIJAY
```

**C2 lives with Susai** even though it is a "check", because it needs the page image and
the OCR engines, which only Layer 2 has. Do not move it.

---

## Branches

```
main                 always runnable. Protected. PR only.
track-a/<thing>      Susai   e.g. track-a/page-router
track-b/<thing>      Maadu   e.g. track-b/a1-extractor
contract/<thing>     either, when src/contracts/ changes
```

Branch off `main`, small branches, merge often. A branch alive for more than a day is a
merge conflict growing quietly.

```bash
git checkout main && git pull
git checkout -b track-a/page-router
# ... work ...
git add src/docintel/router.py tests/test_docintel/test_router.py
git commit -m "feat(docintel): page router with decision ladder"
git push -u origin track-a/page-router
gh pr create --fill
```

---

## Commit messages

```
<type>(<scope>): <what changed>

feat(docintel): page router with decision ladder
fix(ingestion): reject HTML error pages before hashing
test(checks): C1 rejects a paraphrased quote
docs(contract): add ocr_engine to TextFragment
chore(deps): add pymupdf
```

Types: `feat` `fix` `test` `docs` `refactor` `chore`
Scopes: `ingestion` `docintel` `knowledge` `agents` `checks` `orchestrator` `audit` `report` `ui` `contract` `deps`

---

## Never commit these

```
.env                      real API keys
storage/                  downloaded PDFs, MinIO data
*.db  *.sqlite            local databases
__pycache__/  .venv/  node_modules/
*.png from a live run     only fixtures go in
```

`.gitignore` covers these. Before your first push, run `git status` and read it. If you
see a file you did not mean to add, do not `git add -A`.

**If you ever commit a real API key:** tell the team at once, rotate the key on
build.nvidia.com, and do not just delete it in a later commit — it stays in history.

---

## Pull requests

- Title = the commit message style above.
- Body = what it does, what you tested, anything the other person must know.
- Mark it ready only when `pytest` passes locally.
- Review the other person's PR as soon as you see it. A PR sitting unreviewed blocks a track.
- A PR touching `src/contracts/` needs **both** approvals, and a note in the body saying
  what the other side must change.

---

## Order of work

There is no calendar here. Work to the four milestones in `INTERFACE_CONTRACT.md`, and
within your track, work down the steps in your prompt in order — each one's acceptance
test gates the next.

| Milestone | Susai | Maadu |
|---|---|---|
| **M1 · Contracts** | writes `src/contracts/`, PRs it | reviews it, proves the NVIDIA key works on all four slots |
| **M2 · First registry** | signals → router → fixtures committed | model client, A1 + C1 against the stand-in registry |
| **M3 · Real grounding** | OCR cascade, C2, merge, segmentation, `api.py` | A2 + C3, escalation ladder, C4 |
| **M4 · Joint run** | Context Pack, RSS watcher, hardening | C5, A6, dashboard, gold set |

Two rules about order, whatever pace you work at:

- **M1 is first and it is not parallelisable.** Nothing good happens before the contracts
  are merged.
- **M2 is the one to rush.** Until the real registry exists, half the project is coded
  against a guess.

---

## Environment, identical on both machines

```bash
git clone https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git
cd Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

python3.11 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env                 # then put your own NVIDIA key in it
pytest -q
```

Python **3.11**. Not 3.12, not 3.10. Pin it so a bug on one laptop reproduces on the other.

---

## `.env.example`

```ini
NVIDIA_API_KEY=nvapi-xxxxxxxxxxxxxxxxxxxxxxxx
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1

OLLAMA_BASE_URL=http://localhost:11434/v1

DATABASE_URL=sqlite:///storage/pipeline.db
STORAGE_DIR=./storage

LLM_CACHE=1
LLM_CACHE_DIR=./storage/llm_cache
```

`LLM_CACHE=1` is on by default on purpose. See the demo-safety section in both prompt
files — the cache is what makes the demo survive a bad network.

---

## Before you push, every time

```bash
ruff check src tests          # lint
ruff format src tests         # format
pytest -q                     # tests
git status                    # read it
```

Four commands. They take 20 seconds and they prevent most of what goes wrong.
