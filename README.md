# Compliance Regulatory Obligation & Policy Drift Analyzer (Jatayu UC2)

> Service and model names in the documentation are aliases (Service A, Service B, Local service,
> model-a ...). Commands and variable names in the docs that use them must be replaced with your own
> configured values.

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

- Start local Local service (`http://127.0.0.1:11434`) with `embedding-model-a` before running the full suite (see [tests/README.md](tests/README.md)).
- End-to-end CLI:
  ```powershell
  python -m scripts.run_pipeline <pdf_path> --profile <profile.json>
  ```
- See [docs/REPO_GUIDE.md](docs/REPO_GUIDE.md), [docs/INTERFACE_CONTRACT.md](docs/INTERFACE_CONTRACT.md), [docs/ocria-engine-report.md](docs/ocria-engine-report.md), and [PROJECT_RECORD_UC2.md](PROJECT_RECORD_UC2.md).
