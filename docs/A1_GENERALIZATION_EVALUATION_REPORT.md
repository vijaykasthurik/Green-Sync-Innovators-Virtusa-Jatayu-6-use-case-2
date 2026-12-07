# A1 Generalization Evaluation Report

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Component:** `A1Extractor` (`src/agents/a1_extractor.py`, `src/agents/prompts/a1_extractor.md`)  
**Report Date:** 2026-12-07  
**Prompt Version (Frozen):** `a1_extractor.md@3558b245dea8` (`sha256: 3558b245dea867cdd51afad337f6a4c00a3a1d5a178510f5085404ef490656b9`)  
**Model:** `minimaxai/minimax-m3.1-flash` (`temperature = 0.0`, `max_tokens = 4096`, `LIVE_NIM`)

---

## 1. Summary Comparison — Tuned vs. Held-Out

### A. Existing Tuned Dataset *(In-Sample, Prompt-Tuned Result — Not Independent Generalization)*
**Tuned dataset:** **100%** — **14** gold obligations across **3** RBI circulars (`RBI/2023-24/60`, `RBI/2024-25/18`, `RBI/2025-26/64`), Run ID `b10-real-a1-20261206T154942Z`.
- `TP = 14`, `FP = 0`, `FN = 0`
- `Precision = 100.00%`, `Recall = 100.00%`, `F1 = 100.00%`
- `Threshold Exact-Match = 5/5 (100.00%)`
- *Label:* **In-sample, prompt-tuned result.** As documented in [A1_BENCHMARK_LEAKAGE_AUDIT.md](file:///D:/Virtusa/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/docs/A1_BENCHMARK_LEAKAGE_AUDIT.md), the prompt, post-processing, gold set, and scoping were tuned against these exact circulars.

### B. New Held-Out Dataset *(Independent Out-of-Sample Evaluation)*
**Held-out dataset:** **83.33% F1** — **12** gold obligations across **3** previously unseen RBI circulars, with the A1 prompt unchanged (`a1_extractor.md@3558b245dea8`).
- **Run ID:** `heldout-a1-20261207T055028Z` (`LIVE_NIM`, `external_calls = 12`, `cache_hits = 0`)
- **Gold Dataset Version / SHA-256:** `rbi_held_out_gold_v1` / `65431bab917892f190e0093b9119af3e3fdfd7b05e3f385e4f6f91365c7f24c0`
- **Prompt SHA-256:** `3558b245dea867cdd51afad337f6a4c00a3a1d5a178510f5085404ef490656b9`
- **Evaluator SHA-256 (`tests/eval/run.py`):** `98f4ced6c15479b9c4e5154bc42f0afe7ff232165c89963013ebf6d1d99c2090`
- **TP / FP / FN:** `TP = 10`, `FP = 2`, `FN = 2` (`total_gold = 12`, `total_got = 12`)
- **Precision / Recall / F1:** `Precision = 83.33% (0.8333)`, `Recall = 83.33% (0.8333)`, `F1 = 83.33% (0.8333)`
- **C1 Exact Quote Grounding:** `12/12 (100.00%)`
- **Threshold Exact-Match (Contract-Normalized):** `0/1 (0.00%)`
- **Threshold Exact-Match (Strict, No Alias Mapping):** `0/1 (0.00%)`

---

## 2. Held-Out Circulars & Provenance

All three circulars were downloaded directly from `www.rbi.org.in` into `evaluation/held_out/rbi/sources/` and frozen in `evaluation/held_out/rbi/benchmark_manifest.json` **before** running A1:

| Circular ID | Title | Publication Date | Official URL | Source SHA-256 | Gold Obligations |
|---|---|---:|---|---|---:|
| `RBI/2023-24/53` | Fair Lending Practice - Penal Charges in Loan Accounts | 2023-08-18 | `https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12527` | `5550fdfbdac4d11ee68b0bb2d0a548dfc258239459ea9bc5956d0851738db6aa` | 4 |
| `RBI/2023-24/55` | Reset of Floating Interest Rate on EMI based Personal Loans | 2023-08-18 | `https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12529` | `90370a2fa081ff2997e952442f0b6d464ad15e33fa54d77d4532fa2a57eaa35b` | 4 |
| `RBI/2023-24/40` | Framework for Compromise Settlements and Technical Write-offs | 2023-06-08 | `https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12513` | `3cf5a34ec738bf9d1a892bf820693b2ede02aeb0e80f1bef149c3d647c7b731b` | 4 |

---

## 3. Per-Circular Held-Out Breakdown (`heldout-a1-20261207T055028Z`)

| Circular | Gold | Preds | TP | FP | FN | Precision | Recall | F1 | Threshold Exact-Match |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `RBI/2023-24/53` | 4 | 4 | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | N/A (0/0) |
| `RBI/2023-24/55` | 4 | 4 | 2 | 2 | 2 | 0.5000 | 0.5000 | 0.5000 | N/A (0/0) |
| `RBI/2023-24/40` | 4 | 4 | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 0.0000 (0/1) |
| **Total Held-Out** | **12** | **12** | **10** | **2** | **2** | **0.8333** | **0.8333** | **0.8333** | **0.0000 (0/1)** |

---

## 4. Comparator-Normalization Audit & Observed Held-Out Errors

### Comparator Normalization (`src/contracts/obligation.py` & `tests/eval/run.py`)
- `ThresholdSpec.comparator` defines `Literal["<", "<=", ">", ">=", "==", "!=", "max", "min", "exact"] = "=="`.
- `canonicalise_comparator()` maps `exact` ↔ `==`, `max` ↔ `<=`, and `min` ↔ `>=`, preserving raw comparators in `raw_predictions` and `matched_pairs`.
- All three mappings are semantically valid under the contract; no new aliases were added. Both strict (`0/1`) and contract-normalized (`0/1`) threshold scores match on the held-out set.

### Genuine Generalization Gaps Observed (Unmodified Prompt)
1. **`heldout-gold-06` (`RBI-2023-24-55::para-2-v`):** *"REs shall ensure that the elongation of tenor in case of floating rate loan does not result in negative amortisation."* Gold `action = "prohibit"`; A1 predicted `action = "require"` (causing 1 FP + 1 FN).
2. **`heldout-gold-07` (`RBI-2023-24-55::para-2-vi`):** Quarterly borrower statement mentioning *"Annual Percentage Rate (APR)"*. Gold `action = "report"`; A1 predicted `action = "disclose"` (causing 1 FP + 1 FN).
3. **`heldout-gold-12` (`RBI-2023-24-40::annex-para-7`):** *"exceeds three months"* (`>`). Gold `comparator = ">"`; A1 predicted `comparator = ">="` (because the tuned Rule 5 prompt only explicitly listed `==`, `<=`, `>=`).

---

## 5. Methodological Limitations & Governance

1. **Scoped Clause Input:** Like the tuned benchmark, `held_out_clauses.json` evaluates 12 pre-selected normative paragraphs (`4` per circular) rather than full raw multi-page HTML/PDF segmentation (Track A scope).
2. **Single-Annotator Gold Set:** The 12 held-out gold records were authored independently from the official RBI circulars prior to running A1, but have not yet undergone external second-reviewer sign-off.
3. **Single Threshold Sample:** Only `1` of the `12` held-out obligations carried a numeric threshold (`heldout-gold-12`), so threshold exact-match (`0/1`) has high variance.
4. **No Post-Hoc Tuning:** Per anti-leakage rules, `a1_extractor.md@3558b245dea8`, `held_out_gold.json`, and `tests/eval/run.py` were not modified after viewing `heldout-a1-20261207T055028Z`.
