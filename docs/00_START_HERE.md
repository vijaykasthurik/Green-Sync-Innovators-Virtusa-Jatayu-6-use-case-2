# START HERE — Maadu

**Virtusa Jatayu Season 6 · Use case 2 · Regulatory Circular to Live Rule Engine**
**Team: Green Sync Innovators**
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

You are building ****Track B — Agents, Checks, Orchestration and Report** (Layers 0, 3, 4, 5, 6)**.

---

## Read in this order, before you write any code.

| # | File | Why |
|---|---|---|
| 1 | `PROJECT_OVERVIEW.md` | What the whole system does, and how your half fits |
| 2 | `diagrams/png/1_overview.png` | The same thing as a picture |
| 3 | `INTERFACE_CONTRACT.md` | **The seam with the other track. Non-negotiable.** |
| 4 | `REPO_GUIDE.md` | Folders you own, branches, commits, order of work |
| 5 | `PROMPT_SETUP.md` | **Do the setup before any code.** Shared part, then your track's extras |
| 6 | `PROMPT_Maadu.md` | Your full build prompt — concept, then stack, then every step |
| 7 | `PROGRESS_Maadu.md` | Your checklist. Keep it open. Tick as you go. |

Reference while you build:

| File | When |
|---|---|
| `Architecture_v4.pdf` | Any "why is it designed this way" question. 28 pages, all layers and phases |
| `Architecture_v4.docx` | Same, if you want to edit or quote it |
| `diagrams/png/4_layer3_to_6_agents_and_gate.png` and `diagrams/png/5_phases_2_to_6_rule_lifecycle.png` | **Your layers, in detail** |
| `architecture_v4.mermaid` | Diagram source, five blocks. Render each on its own |
| `PROMPT_INTEGRATION.md` | When both halves exist. Maadu drives it, Susai is on call |

---

## Setup

Full setup instructions are in `PROMPT_SETUP.md`. The short version:

```bash
git clone https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2.git
cd Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

cp .env.example .env               # put your own keys in it
pytest -q
```

Python **3.11**. Not 3.12, not 3.10.

Then: `git checkout -b track-b/client` and start at step **B1** in your prompt.

---

## The three things that matter most for you

1. **A1 and A2 must be different model families.** Same model twice makes the same
   mistake twice, C3 says "agree", and the maker-checker is theatre. This is a design
   requirement, not a tuning choice.

2. **Agents never escalate; the orchestrator does.** Never put `needs_human` in a prompt.
   A model's confidence is not evidence, and a model that can escalate can also decline to
   — exactly in the confident-and-wrong case that matters.

3. **The PDF highlight, step B9.** Click a finding, see the sentence highlighted on the
   page. That single interaction is the pitch. Build it before anything cosmetic.

---

## Using these files with an AI coding assistant

The prompt file is written to be pasted in sections. A workflow that works:

1. Paste `INTERFACE_CONTRACT.md` first, and say: *these types are fixed, do not change them.*
2. Paste **one step** from your prompt — never the whole file at once.
3. Ask for the implementation **and its test**, together.
4. Run the acceptance test in that step. If it fails, paste the failure back.
5. Only then move to the next step.

Do not paste the whole prompt and ask for the whole track. You get plausible code that
does not fit the contract, and you will spend longer fixing it than writing it.

Keep two rules in every conversation with the assistant:

- **It may not change anything in `src/contracts/`.** That is a PR both of you approve.
- **It may not relax an acceptance criterion.** If a test is hard to pass, the code is
  wrong, not the test.

---

## If you get stuck

1. Write the failing test first.
2. Re-read the acceptance criterion — the expected number is usually written there.
3. Contract problem? Open an issue, agree with the other track, PR the contract.
   Never work around it quietly in your own code.
4. Timebox anything environmental to two hours, then take the documented workaround and
   move on. A working pipeline beats a perfect install.

**You are never blocked by the other track.** The fixtures exist exactly so that neither
of you has to wait.
