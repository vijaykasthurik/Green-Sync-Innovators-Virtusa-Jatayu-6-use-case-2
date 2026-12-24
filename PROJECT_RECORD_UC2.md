# Project Record — Jatayu Use Case 2 (Regulatory Compliance Analyzer)

This record tracks major integration decisions, milestones, and declared limitations across Track A (Ingestion / DocIntel) and Track B (Extraction / Verification / Audit / Adjudication).

---

## 1–7. Architecture & Integration Milestones
- **Layers 1–2 (`src/ingestion/`, `src/docintel/`):** Watch/store, PyMuPDF born-digital extractor, deterministic page router (`TEXT_ONLY`, `HYBRID`, `OCR_NEEDED`, `EMPTY`), two-engine OCR cascade, reading-order merge, deterministic segmentation, and Context Pack builder.
- **Layers 3–6 (`src/knowledge/`, `src/agents/`, `src/checks/`, `src/orchestrator/`, `src/audit/`):** Hybrid `embedding-model-a` + BM25 policy index, dual-extractor maker-checker (`A1`/`A2`, `C1`, `C3`), 3-valued AST applicability (`C4`), multi-agent debate (`A3`/`A4`/`A5`), gap analysis (`A6`), and SHA-256 hash-chained SQLite audit log (`C6`).
- **OCR History:** PaddleOCR / `OCR_ENABLE_PADDLE` was removed (`cleanup/remove-paddle` @ `5884805`, protobuf unpinned); `ocria-nano@1.5.0` was added as an optional `OcrEngine` (`ingestion/ocria-engine` @ `204fe2e`) and set as default primary (`ocria-nano -> rapidocr`) in `ocr/primary-and-accuracy`.

---

## 8. Declared Defects & Known Limitations

### Fallback path (RapidOCR) — declared defect
```text
Fallback path (RapidOCR) — declared defect
  C1 grounding: 3/7 on rbi_msme_amendment_2026_scanned.pdf
  Corruptions:  ₹20 lakh -> "R20 lakh" / "20 lakh"
                ₹25 lakh -> "R25 lakh"
                one line dropped on page 2
```

### Runtime & Evaluation Caveats
- A clone that has not run `lit models pull ocria-nano` automatically falls back to `RapidOCR` with unavailability and currency-corruption warnings recorded in `DocumentRecord.warnings`, page trace records, and `AuditLog`.
- OCR weights `ocria-nano` are under a modified Open RAIL-M licence (free for research, personal use, and organisations under USD 2M revenue and funding; commercial licence required above that); `OCR_BACKEND=rapidocr` restores the Apache-2.0 path with one environment variable.
- Simulated `L0`–`L5` benchmark (`40` pages × `6` levels × `2` engines = `480` page-OCRs, `2464.30 s`, frozen at `a9fc67f`) in [docs/ocr-accuracy-report.md](docs/ocr-accuracy-report.md) yields §3.7 decision-rule verdict **`KEEP_OCRIA_NANO_DEFAULT`** (`9/9` PASS; `ocria-nano` leads `rapidocr` on M3 `[0.9763–0.9826 vs 0.8120–0.9336]`, while `rapidocr` never emits `U+20B9` `[0/73]` at any level).
- **Table extraction from degraded scans is NOT a solved capability in this system:** KVB p25 (`61×4` ground truth) is structurally exact only at `L0` (`[61, 4]`); `ocria-nano` over-segments rows at `L1`–`L2` (`[64, 4]`) and hallucinates 6 columns at `L3`–`L5` (`[61–63, 6]`, misaligning cells), while `rapidocr` collapses to `[30, 2]`/`None`/`[28, 2]`. Degraded real-world RBI circular scans remain UNTESTED.
