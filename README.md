# Compliance Regulatory Obligation & Policy Drift Analyzer (Jatayu UC2)

## OCR Engine & Licence Position

> **IMPORTANT — Default OCR Backend Licence (`ocria-nano`):**
> Default OCR cascade runs `ocria-nano -> rapidocr`. OCR weights `ocria-nano` are under a **modified Open RAIL-M licence**: **free for research, personal use, and organisations under USD 2M revenue and funding**; **commercial use by a larger organisation requires a commercial licence**.
>
> **Apache-2.0 Runtime Path (No Code Change):** Set `OCR_BACKEND=rapidocr` to run 100% on the Apache-2.0 `RapidOCR` -> `docTR` path with **no code change**.
>
> **Weights & Fallback Note:** Model weights (`ocria-nano@1.5.0`) are **not committed** to the repository (`lit models pull ocria-nano`). Any fresh clone that has not pulled weights automatically falls back to `RapidOCR` with the reason and fallback quality warning recorded in the run artefact and per-page audit log.

---

## Setup & Tests

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,ocr,ocria]"
```

- Copy `.env.example` to `.env` and add your `BEDROCK_API_KEY_*` keys (local Ollama is no longer used).
- Seed the live rule store before starting the app on a fresh setup (runs without live rules show a visible `no_rules` warning: `"Compared with no system rule — there are no live rules in the rule store"`):
  ```powershell
  python -m src.mockbank.seed --actor "setup"
  ```
- End-to-end CLI:
  ```powershell
  python -m scripts.run_pipeline <pdf_path> --profile <profile.json>
  ```
- Demonstration accounts, one per role (`analyst@vincara.os` … `viewer@vincara.os`):
  ```powershell
  python -m scripts.seed_demo_accounts
  ```
  **Their default passwords are public** (they are in that script): set the `VINCARA_PW_*` environment variables listed in `.env.example` before running it for anyone outside the team or on a shared machine.
- See [docs/REPO_GUIDE.md](docs/REPO_GUIDE.md), [docs/INTERFACE_CONTRACT.md](docs/INTERFACE_CONTRACT.md), [docs/ocria-engine-report.md](docs/ocria-engine-report.md), and [PROJECT_RECORD_UC2.md](PROJECT_RECORD_UC2.md).

## Multi-worker Deployment

When running with more than 1 worker (`WEB_CONCURRENCY > 1` or `UVICORN_WORKERS > 1`), `API_SESSION_SECRET` **must** be set so every worker shares the same session HMAC key. The API refuses to start otherwise.

### `LLM_CACHE` Production Default

Set **`LLM_CACHE=0`** in production. Leaving `LLM_CACHE=1` can replay a stale A1/A2 extraction disagreement across runs (and C3 retries only change the cache key via `disagreement_hint` rather than bypassing cache explicitly). Reserve `LLM_CACHE=1` for offline tests and deterministic demo replays only.
