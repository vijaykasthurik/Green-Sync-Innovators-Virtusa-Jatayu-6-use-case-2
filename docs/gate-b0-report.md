# Gate B0 — `ocria-nano` Compatibility Probe Report

**Branch:** `ingestion/gate-b0` (branched from `cleanup/remove-paddle` @ `5884805`; zero changes to `src/`, `tests/`, `scripts/`, `pyproject.toml`, or `.venv`)  
**Environments:**
- `ocria-nano@1.5.0` extractor: `<artifact-scratch>/stage0_venv` (`liteparse==2.23.4`) — `b0_extract_ocria.py`
- Track A adapter & baseline comparison: repo `.venv` — `b0_eval_adapter.py` (scratch only)  
**Scope Guarantees:**
- Zero edits to `src/`, `tests/`, `scripts/`, `pyproject.toml`, `.venv`, or `src/contracts/`.
- Zero `is_complex()` routing anywhere.
- Zero live LLM API calls (`0` calls).
- Zero held-out (`rbi_pdf_v2`) scoring.

---

## Executive Summary (`B0-1` .. `B0-6`)

| ID | Check | Result | Verdict |
|---|---|---|---|
| **B0-1** | Scratch adapter mapping `ocria-nano` `TextItem`s into Track A `TextFragment` -> `merge.merge_page` -> `merge.join_text()` -> `segment()` | Executed cleanly on KVB p25 and `rbi_msme_amendment_2026_scanned.pdf` (pp. 1–2) with `0` edits to Track A (`page_wh = [612.0, 792.0]` pt matches PyMuPDF directly; `TextFragment` `extra="forbid"` satisfied) | **PASS** |
| **B0-2** | Table structure on `kvb_msme_policy.pdf` p25 (61 rows × 4 cols = `61 × 3 = 183` table `" \| "` delimiters) | **Row breaks `\n`: `60` (`61` rows, >= 60 PASS).** **`" \| "` delimiters: `183` OCR-only / `184` single-page with `"Classification \| PUBLIC"`** vs current `RapidEngine` **`183` OCR-only / `184` single-page `" \| "`** (and `185` raw `'|'` single-page only because RapidOCR corrupted `'Steel'` -> `'Stee\|'`) | **FLAGGED FOR SPEC-OWNER RULING** *(exact `183 == 183` / `184 == 184` clean `" \| "` parity, but strictly `184 < 185` against the `185` literal target)* |
| **B0-3** | Offset integrity (`registry.full_text[c.char_start:c.char_end] == c.text`) | KVB p25 (`2/2` clauses, `2,461` chars): **`100%` (`0` mismatches)**; R3 scanned (`8/8` clauses, `1,855` chars): **`100%` (`0` mismatches)** | **PASS (`100%`)** |
| **B0-4** | C1 re-grounding (`0` API calls) over all `7` unique canonical Phase 1 quotes (`rbi_msme_amendment_2026` pp. 1–2) | `ocria-nano`: **`7 / 7` (`find_quote` and strict C1 `ground()`)** vs current Track A (`doctr` p1 + `rapidocr` p2): **`3 / 7`** (`0` Phase 1 obligations exist on KVB p25 Annexure 1 table) | **PASS (`7/7 >= 3/7`)** |
| **B0-5** | OCR confidence integrity on `ocria-nano` fragments | `kvb_p25` (`244` OCR items): `exact_1.0_count = 0`, `none_count = 0` (`0.828..0.999`, mean `0.9889`); `r3_p1` (`27`): `exact_1.0_count = 0`, `none_count = 0` (`0.941..0.999`); `r3_p2` (`9`): `exact_1.0_count = 0`, `none_count = 0` (`0.974..0.996`) | **PASS (`0` coerced `1.0`, `0` `None`)** |
| **B0-6** | Median seconds/page (3 runs, cache OFF, same machine) | KVB p25: `2.2898s` vs `RapidEngine` `5.8382s` (`2.55x` faster). R3 p1: `1.5249s` vs `RapidEngine` `6.6960s` / `DoctrEngine` `4.4825s` / uncached `OcrCascade` `11.1564s`. R3 p2: `0.9969s` vs `RapidEngine` `3.9897s` / `DoctrEngine` `2.2757s` / uncached `OcrCascade` `3.5755s`. R3 2 pp combined: `1.9400s` (`0.9700s/page`) | **Measured (informational)** |

---

## Detailed Evidence

### `B0-1` — Scratch Adapter & Coordinate Compatibility
- **Script paths (outside repo in `<artifact-scratch>/`):** `b0_extract_ocria.py` (`stage0_venv`) and `b0_eval_adapter.py` (`.venv`).
- `ocria-nano` emits `TextItem(text, x, y, width, height, font_name, confidence)` in PDF point coordinates (`612.0 x 792.0` pt on both test PDFs, matching PyMuPDF `page.rect`):
  - `kvb_p25`: `247` items total = `3` native items (`font_name in {"Calibri", "Verdana-Bold", "Verdana"}`, `confidence=None`) + `244` OCR items (`font_name="OCR"`, `confidence` float; `max_x1=509.02, max_y1=690.03`).
  - `r3_p1`: `27` OCR items, `0` native items (`max_x1=540.65, max_y1=674.68`).
  - `r3_p2`: `9` OCR items, `0` native items (`max_x1=541.38, max_y1=369.52`).
- Mapping `bbox = (x, y, x + width, y + height)` into `OcrResult` and `TextFragment(source=SourceKind.OCR, ocr_engine="ocria-nano", ...)` ran Track A's unmodified `assemble_ocr_table()`, `unit_confidence_warnings()`, `validate_ocr_lexically()`, `merge_page()`, `join_text()`, and `segment()` without modifying any repository source file and keeping `TextFragment` (`extra="forbid"`) intact.

---

### `B0-2` — KVB Page 25 Table Fidelity & Exact `185` Pipe Breakdown

On `kvb_msme_policy.pdf` page 25 (`Annexure - 1 - List of identified clusters under ADEETIE scheme`, 61 rows = header + 60 numbered rows, 4 columns):
- `assemble_ocr_table()` reconstructed exact **`(61, 4)`** grid dimensions (`61` rows × `4` columns).
- Exact pipe (`"|"`, `" | "`) and row-break (`"\n"`) comparison via `merge.join_text()`:

| Pipeline Variant | Raw `\|` Count | `" \| "` Separator Count | `\n` Row Breaks | Explanation of Pipe Count |
|---|---:|---:|---:|---|
| **`ocria-nano` OCR-only `join_text()`** | 183 | **183** | **60** | `61 rows × 3` valid column `" \| "` separators = `183`; `0` word corruptions. |
| **`ocria-nano` + single-page native chrome** | 184 | **184** | **60** | `183` table `" \| "` + `1` native header `"Classification \| PUBLIC"`. |
| **Current Track A `RapidEngine` (`after_c` full-doc `Clause.text`)** | 184 | **183** | **60** | `183` table `" \| "` + `1` corrupted cell `'Stee\| re-rolling'` (`"Classification \| PUBLIC"` stripped by 25-page header stripper). |
| **Current Track A `RapidEngine` + single-page PyMuPDF (`E3` baseline)** | **185** | **184** | 61 | `183` table `" \| "` + `1` native header `"Classification \| PUBLIC"` + `1` RapidOCR corruption `'Stee\| re-rolling'`. |

#### OCR Text Differences Across All 61 KVB p25 Rows (`RapidEngine` vs `ocria-nano`)
- **Fixed by `ocria-nano` (5 cells corrected):**
  - Row 25: `RapidEngine` `'Kamataka'` -> `ocria-nano` **`'Karnataka'`**
  - Row 30: `RapidEngine` `'Batala, Jalandhar Lud hiana'` -> `ocria-nano` **`'Batala, Jalandhar Ludhiana'`**
  - Row 33: `RapidEngine` `'Kamataka'` -> `ocria-nano` **`'Karnataka'`**
  - Row 52: `RapidEngine` `'Stee\| re-rolling'` + `'Puniab'` -> `ocria-nano` **`'Steel re-rolling'`** + **`'Punjab'`**
- **Introduced by `ocria-nano` (2 minor 1-character typos):**
  - Row 13: `RapidEngine` `'Ankleshwar & Panoli'` -> `ocria-nano` `'Ankleshwar & Panol'`
  - Row 54: `RapidEngine` `'Steel re-rolling'` -> `ocria-nano` `'Steel re-olling'` *(flagged automatically by Track A's `B2:column_consistency` lexical check -> `lexical_doubt=True`, `groundable=False`)*

**Gate B0-2 Assessment:** By the literal wording `"Pipes >= 185 ... Lower = FAIL"` in `RULING_stage0_result_and_next.md`, `184` single-page (`183` OCR-only) is 1 short of `185` **only** because `ocria-nano` did not hallucinate `'Stee|'` inside `'Steel re-rolling'`. Under valid `" | "` column separators, `ocria-nano` achieves exact parity (`183/183` OCR-only, `184/184` single-page) and `60/60` row breaks. This exact arithmetic discrepancy is surfaced without alteration for final owner ruling before any Option B integration order proceeds.

---

### `B0-3` — Segment Span Integrity (`full_text[char_start:char_end] == text`)

| Segmented Registry | Clauses | `full_text` Chars | Mismatches | Byte-Exact |
|---|---:|---:|---:|---|
| KVB p25 (`ocria-nano` + LiteParse native) | 2 | 2,461 | 0 | **True (`100%`)** |
| KVB p25 (`ocria-nano` + PyMuPDF native) | 2 | 2,461 | 0 | **True (`100%`)** |
| R3 Scanned pp. 1–2 (`ocria-nano`) | 8 | 1,855 | 0 | **True (`100%`)** |
| R3 Scanned pp. 1–2 (`current_track_a`: `doctr` + `rapidocr`) | 8 | 1,765 | 0 | **True (`100%`)** |

---

### `B0-4` — C1 Re-Grounding (`0` API Calls)

Checked all `7` unique canonical Phase 1 quotes from `rbi_msme_amendment_2026` (`storage/runs/fix_r1_real_policy.json`, `fix_r2_c0_r1_r4.json`, `stage6_rbi_amendment_bare.json`). *(`kvb_msme_policy.pdf` p25 is Annexure 1 and has `0` Phase 1 obligations in `storage/runs/`.)*

| Page | Quote Key | Canonical Quote Excerpt | Current Track A (`find_quote` / `C1`) | `ocria-nano` (`find_quote` / `C1`) | Current Track A Failure Cause |
|---:|---|---|---|---|---|
| 1 | `p1-collateral-20l` | `"Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh extended to units in the MSE sector."` | `0` / `False` (`quote_not_present_in_source`) | **1 / `True` (`exact_match`)** | `doctr` emitted `'R20 lakh'` |
| 1 | `p1-pmegp-kvic` | `"Banks are also advised to extend collateral-free loans up to ₹20 lakh to all units financed under the Prime Minister Employment Generation Programme (PMEGP) administered by KVIC."` | `0` / `False` (`quote_not_present_in_source`) | **1 / `True` (`exact_match`)** | `doctr` emitted `'20 lakh'` (dropped `'₹'`) |
| 1 | `p1-good-track-25l` | `"Banks may, on the basis of good track record and financial position of the MSE units, increase the limit to dispense with the collateral requirement for loans up to ₹25 lakh as per their internal policy."` | `0` / `False` (`quote_not_present_in_source`) | **1 / `True` (`exact_match`)** | `doctr` emitted `'R25 lakh'` |
| 1 | `p1-cgtmse` | `"(c) Banks may avail the benefit of Credit Guarantee Scheme cover, where applicable."` | `1` / `True` (`exact_match`) | **1 / `True` (`exact_match`)** | — |
| 2 | `p2-gold-silver` | `"(d) However, accepting gold and silver as collateral pledged voluntarily by borrowers for loans sanctioned by the banks upto the collateral free limit, will not be construed as a violation of the above mandate”."` | `0` / `False` (`quote_not_present_in_source`) | **1 / `True` (`exact_match`)** | `rapidocr` dropped middle line (`"voluntarily by not be construed"`) and emitted ASCII `"` instead of `”` |
| 2 | `p2-para-6-5` | `"Paragraph 6.5 shall stand deleted."` | `1` / `True` (`exact_match`) | **1 / `True` (`exact_match`)** | — |
| 2 | `p2-effective-date` | `"The above amendment shall come into force for all loans to MSE borrowers sanctioned or renewed on or after April 01, 2026."` | `1` / `True` (`exact_match`) | **1 / `True` (`exact_match`)** | — |
| **Total** | **7 canonical quotes** | — | **`3 / 7`** | **`7 / 7`** | — |

- Also noteworthy: on p1 header, `ocria-nano` preserved Devanagari **`'भारतीय रिज़र्व बैंक'`** identically to native PyMuPDF text, whereas `doctr` produced `'HRA Ryd do :'`.
- **Synthetic-scan caveat:** `rbi_msme_amendment_2026_scanned.pdf` is a clean synthetic rasterization (`612x792`), so `B0-4` measures clean rasterized OCR accuracy rather than degraded camera/scanner noise (§4.4 real-scan validation remains untested until real scanned circulars are supplied).

---

### `B0-5` — OCR Confidence Distribution

| Page | Engine | OCR Items | Native Items | `none_count` (OCR) | `exact_1.0_count` | `< 0.85` Count | Min Conf | Max Conf | Mean Conf |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| KVB p25 | `ocria-nano` | 244 | 3 | **0** | **0** | 1 (`'55'` at `0.828`) | 0.8280 | 0.9990 | 0.9889 |
| R3 p1 | `ocria-nano` | 27 | 0 | **0** | **0** | 0 | 0.9410 | 0.9990 | 0.9884 |
| R3 p2 | `ocria-nano` | 9 | 0 | **0** | **0** | 0 | 0.9740 | 0.9960 | 0.9882 |
| R3 p1 *(baseline)* | `doctr` (`process_document`) | 26 | 0 | 0 | 0 | 1 (`0.6112`) | — | — | — |
| R3 p2 *(baseline)* | `rapidocr` (`process_document`) | 8 | 0 | 0 | 0 | 0 | — | — | — |

---

### `B0-6` — Median Wall-Clock Time per Page (3 Runs, Idle CPU, Cache Disabled)

| Target | `ocria-nano` Run Seconds | `ocria-nano` Median (s/page) | Current Engine Runs | Current Median (s/page) | Speedup (`ocria-nano`) |
|---|---|---:|---|---:|---:|
| **KVB p25 (1 p)** | `[4.8616, 2.1597, 2.2898]` | **2.2898** | `RapidEngine`: `[9.5415, 5.8382, 5.8030]` | 5.8382 | **2.55x** |
| **R3 p1 (1 p)** | `[1.9567, 1.4940, 1.5249]` | **1.5249** | `RapidEngine`: `[10.7567, 6.6960, 6.5257]`<br>`DoctrEngine`: `[4.4914, 4.4825, 4.4719]`<br>`OcrCascade` (uncached): `[11.1564, 11.2206, 11.0949]` | 6.6960 / 4.4825 / 11.1564 | **2.94x–7.32x** |
| **R3 p2 (1 p)** | `[1.1877, 0.9014, 0.9969]` | **0.9969** | `RapidEngine`: `[5.1292, 3.9897, 3.5051]`<br>`DoctrEngine`: `[2.2757, 2.2606, 2.2785]`<br>`OcrCascade` (uncached): `[3.6910, 3.5755, 3.5243]` | 3.9897 / 2.2757 / 3.5755 | **2.28x–4.00x** |
| **R3 pp. 1–2 combined** | `[3.2898, 1.9400, 1.8770]` | **1.9400 total (`0.9700/page`)** | — | — | — |
