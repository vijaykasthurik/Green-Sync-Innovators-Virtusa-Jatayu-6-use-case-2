# LiteParse + OCRia-nano-1.5 Ingestion Report — Stage 0 Gate Result (`FAIL`)

**Branch:** `ingestion/liteparse` (branched from `integration/fix-round-2` @ `d24861f`)  
**Work Order:** `WORKORDER_liteparse_ingestion.md` + `Ruling — LiteParse pre-flight questions` (13 December 2026)  
**Stage 0 Probe Package:** `liteparse==2.23.4` + `ocria-nano@1.5.0` (isolated in scratch `stage0_venv`; **zero changes made to `src/`, `pyproject.toml`, `tests/`, `scripts/`, or `.venv`**)  
**Gate Verdict:** **`FAIL` at Stage 0 (`S0-1 = False`, `S0-2 = False`, `S0-3 = FAIL on pg.text`) — Execution halted before Stage 1 per Work Order §1.3 & Ruling §2.**

---

## 1. Stage 0 Gate Decision Summary

Ruling §2 defines the binding Stage 0 gate:

> `PASS = (S0-1 returns explicit character offsets OR S0-2 reconstruction is BYTE-EXACT)`  
> `A reconstruction that needs normalisation, a tolerance, a heuristic, a whitespace rule, or "close enough" is a FAIL. There is no partial pass.`  
> `AND S0-3 shows no delimiter loss AND S0-4 is answered either way, honestly.`  
> `FAIL -> stop with zero changes to src/. Write the failure report. Wait.`

| Check | Prompt | Outcome | Measured Fact |
|---|---|---|---|
| **S0-1** | **P150** | **FAIL (`False`)** | `liteparse.types.TextItem` has 21 fields and carries **no** start/end character index or offset into `result.text` or `page.text` (even with `extract_text_metadata=True`). |
| **S0-2** | **P151** | **FAIL (`False`)** | `result.text` / `page.text` is **not** a lossless concatenation of `text_items` under any constant joining rule (`""`, `" "`, or `"\n"`). Byte equality failed on every document and mode tested (`delta = +11 B` to `+2,266 B`) because LiteParse constructs `page.text` via 2D spatial grid projection (`[liteparse] project: 1.6ms`), inserting variable indentation and blank lines from `(x, y)` geometry. |
| **S0-3** | **P152** | **FAIL on `result.text` (`json`/`text`)** | On `kvb_msme_policy.pdf` page 25 (4×60 scanned table), current Track A `join_text` produces `2,462` chars (`2,466 B`) with **`185` pipe delimiters (`" | "`)** and **`60` `\n` row breaks**. LiteParse `fmt="json"` (`ocria-nano`) produces `4,115` chars with **`1` pipe** (`Classification | PUBLIC` only — `0` cell delimiters across all 60 rows) and `table_blocks=[]`. Under `fmt="markdown"`, `pg.markdown` (`2,709` chars) emits `310` Markdown pipes (`rbi_msme_master_direction_2026.pdf` p12 emits HTML `<table>` with `0` Markdown pipes) while stripping header/footer chrome (`Classification | PUBLIC`, `Page 25 of 25`). |
| **S0-4** | **P153** | **Answered honestly** | `ocria-nano@1.5.0` (SHA-256 verified by `lit models pull --from`) **does** return real per-item OCR confidences (`float`, `0.828`–`0.999`, **`exact_1.0_count = 0`**) on OCR items (`font_name="OCR"`), and `None` on native PDF text items (`font_name` from PDF). |

Because **both S0-1 and S0-2 failed** (and `result.text` relies on 2D whitespace grid projection rather than byte-exact item concatenation, meaning quote grounding against `result.text` would require substring search or whitespace heuristics), **execution stopped cleanly after Stage 0 with zero changes to `src/`**.

---

## 2. Stage 0 Evidence (`P150`–`P153`, Untruncated Probe Output)

Probe script: isolated standalone script (`stage0_probe.py`) run inside scratch `stage0_venv` (`liteparse==2.23.4`, Python `3.11.9`), using `ocria-nano@1.5.0` (`77,552,015` bytes, `complete=True`, installed at `C:\Users\akash s.m\AppData\Local\liteparse\models\ocria-nano`).

### 2.1 `S0-1` (`P150`) — Three Consecutive Raw `TextItem` Objects (Verbatim JSON)

Source: `tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf`, page 1 (`ocr_enabled=False`, `extract_blocks=True`):

```json
[
  {
    "text": "भारतीय \uFFFDरज़वर्बैंक",
    "x": 263.8205871582031,
    "y": 79.241455078125,
    "width": 84.42300415039062,
    "height": 16.90924072265625,
    "font_name": "IJFONN+NirmalaUI-Bold",
    "font_size": 1.0,
    "font_height": null,
    "font_ascent": null,
    "font_descent": null,
    "font_weight": null,
    "text_width": null,
    "font_is_buggy": false,
    "mcid": null,
    "fill_color": null,
    "stroke_color": null,
    "char_codes": [],
    "trailing_space_generated": false,
    "confidence": null,
    "rotation": 0.0,
    "words": []
  },
  {
    "text": "_________________________RESERVE BANK OF INDIA____________________________",
    "x": 71.90399932861328,
    "y": 93.5279541015625,
    "width": 492.52789306640625,
    "height": 17.18402099609375,
    "font_name": "Arial-BoldMT",
    "font_size": 1.0,
    "font_height": null,
    "font_ascent": null,
    "font_descent": null,
    "font_weight": null,
    "text_width": null,
    "font_is_buggy": false,
    "mcid": null,
    "fill_color": null,
    "stroke_color": null,
    "char_codes": [],
    "trailing_space_generated": false,
    "confidence": null,
    "rotation": 0.0,
    "words": []
  },
  {
    "text": "www.rbi.org.in",
    "x": 267.77996826171875,
    "y": 107.445068359375,
    "width": 76.38458251953125,
    "height": 15.72332763671875,
    "font_name": "Arial-BoldMT",
    "font_size": 1.0,
    "font_height": null,
    "font_ascent": null,
    "font_descent": null,
    "font_weight": null,
    "text_width": null,
    "font_is_buggy": false,
    "mcid": null,
    "fill_color": null,
    "stroke_color": null,
    "char_codes": [],
    "trailing_space_generated": false,
    "confidence": null,
    "rotation": 0.0,
    "words": []
  }
]
```

*(Checked `extract_text_metadata=True` as well: it populates `font_height`, `font_ascent`, `font_descent`, `font_weight`, `text_width`, `fill_color`, `stroke_color`, `char_codes`, and `trailing_space_generated`, still with zero character offset fields. Also note the native Devanagari `\uFFFD` replacement glyph in `"भारतीय \uFFFDरज़वर्बैंक"` on item 0.)*

### 2.2 `S0-2` (`P151`) — Byte-Exact Reconstruction Results

Tested by encoding both reconstructed strings (`"".join`, `" ".join`, `"\n".join` of ordered `TextItem.text`) and LiteParse's `page.text` / `result.text` as UTF-8 bytes and asserting equality:

| Document / Run | Scope & Joiner | Reconstructed Bytes | Target (`pg.text` / `res.text`) Bytes | Byte Delta | Byte-Exact? |
|---|---|---|---|---|---|
| `rbi_msme_amendment_2026.pdf` (`fmt="json"`, native) | Page 1, `""` | `1,486` | `1,710` | `+224` | **False** |
| | Page 1, `" "` | `1,513` | `1,710` | `+197` | **False** |
| | Page 1, `"\n"` | `1,513` | `1,710` | `+197` | **False** |
| | Full doc (2 pp), `""` | `1,907` | `2,171` | `+264` | **False** |
| | Full doc (2 pp), `" "` / `"\n"` | `1,944` | `2,171` | `+227` | **False** |
| `rbi_msme_amendment_2026.pdf` (`fmt="text"`, native) | Full doc (2 pp), `""` / `" "` | `1,907` / `1,944` | `2,171` | `+264` / `+227` | **False** |
| `rbi_msme_amendment_2026.pdf` (`fmt="markdown"`, native) | Full doc (2 pp), `""` / `" "` | `1,907` / `1,944` | `1,955` | `+48` / `+11` | **False** |
| `rbi_msme_master_direction_2026.pdf` p12 (`fmt="json"`, native) | Page 12, `""` / `" "` | `910` / `1,011` | `1,815` | `+905` / `+804` | **False** |
| `rbi_ucb_credit_facilities_2026.pdf` p3 (`fmt="json"`, native) | Page 3, `""` / `" "` | `742` / `761` | `1,067` | `+325` / `+306` | **False** |
| `rbi_msme_amendment_2026_scanned.pdf` (`ocria-nano`) | Page 1, `""` / `" "` | `1,444` / `1,470` | `1,616` | `+172` / `+146` | **False** |
| | Full doc (2 pp), `""` / `" "` | `1,868` / `1,903` | `2,055` | `+187` / `+152` | **False** |
| `kvb_msme_policy.pdf` p25 (`ocria-nano`) | Page 25, `""` / `" "` | `1,849` / `2,095` | `4,115` | `+2,266` / `+2,020` | **False** |

Concrete inspection of `pg0.text`:
`'भारतीय \ufffdrज़वर्बैंक\n    _________________________RESERVE BANK OF INDIA____________________________\n www.rbi.org.in\n\n    RBI/2025-26/206\n    FIDD.MSME & NFS.BC.No.12/06.02.31/2025-26        February 09, 2026\n\n'`
Variable counts of leading/inline spaces (`1`, `4`, `8`, `15` spaces, `\n\n`) come from coordinate grid projection (`[liteparse] project`), not any constant separator.

### 2.3 `S0-3` (`P152`) — Tabular Page Character & Delimiter Comparison vs Current Path

| Page Tested | Current Track A Path (`PyMuPDF` / `RapidOCR` + `merge.join_text`) | LiteParse `fmt="json"` (`pg.text`) | LiteParse `fmt="markdown"` (`pg.markdown`) |
|---|---|---|---|
| **`kvb_msme_policy.pdf` p25** *(4×60 scanned cluster table)* | **`rapidocr`** (`mean_conf=0.9884`, `nat=3`, `ocr=244`, `bucket=ocr_needed`, `reason='text-poor, image-dominated'`) -> `2,462` chars (`2,466 B`), **`185` pipes (`" \| "`)**, **`60` `\n` row breaks** | `4,115` chars (`+1,653` padding chars), **`1` pipe** (header `"Classification \| PUBLIC"` only — **`0` cell delimiters inside the 60 rows**), `71` `\n`, `table_blocks=[]` | `2,709` chars, **`310` pipes**, cleanly structured Markdown rows `\| 1 \| Brass \| Haryana \| Jagadhari \|`, **but** strips `"Classification \| PUBLIC"` and `"Page 25 of 25"` (`pg.text` still `4,115` chars with `1` pipe) |
| **`rbi_msme_master_direction_2026.pdf` p12** *(Annex I native reporting grid)* | `959` chars joined (`1,571` raw `get_text`), `0` pipes/`0` `\n` in `join_text`, `find_tables()` extracts `1` table × `11` rows | `1,763` chars (`+804` over `join_text`), `0` pipes, `51` `\n`, spacing-aligned columns (`table_blocks=[]` with `output_format="json"`) | `2,478` chars rendered as **raw HTML `<table><tr><th>...`** (`0` Markdown pipes) |
| **`rbi_ucb_credit_facilities_2026.pdf` p3** *(housing loan & Tier 1–4 table)* | `755` chars joined (`787` raw `get_text`), `0` pipes/`0` `\n` in `join_text`, `find_tables()` extracts `1` table × `4` rows | `1,061` chars (`+306` over `join_text`), `0` pipes, `27` `\n`, spacing-aligned rows | `954` chars, **`15` Markdown pipes** (`\| Category of UCB \| Limit ... \|`) |

### 2.4 `S0-4` (`P153`) — OCR Confidence Check (`ocria-nano@1.5.0`)

Sample OCR `TextItem`s from `rbi_msme_amendment_2026_scanned.pdf` and `kvb_msme_policy.pdf` p25:
- **`rbi_msme_amendment_2026_scanned.pdf` (2 pp, `ocria-nano`):** `36/36` items carry `float` confidence (`min = 0.941000`, `max = 0.999000`, `mean = 0.988333`, **`exact_1.0_count = 0`**), `font_name = "OCR"`.
- **`kvb_msme_policy.pdf` p25 (1 p, `ocria-nano`):** `244/247` items are OCR (`font_name = "OCR"`) with `float` confidence (`min = 0.828000`, `max = 0.999000`, `mean = 0.988939`, **`exact_1.0_count = 0`**); the `3` native PDF header/footer items carry `confidence = None`.
- **Native PDF items (`rbi_msme_amendment_2026.pdf`):** all items carry `confidence = None` (`TextItem` docstring: *"None for native PDF text"*).

---

## 3. Environment & Dependency Snapshot (Untouched `.venv`)

Because Stage 0 failed, **Stage 1 was never entered**, and `.venv` remains completely untouched at the `integration/fix-round-2` (`d24861f`) baseline:
- `.venv`: `liteparse` **not installed**; `protobuf==7.36.2`, `streamlit==1.68.0`, `onnxruntime==1.32.0`, `numpy==2.4.6`, `pymupdf==2.2`, `rapidocr-onnxruntime==1.4.4`, `python-doctr==1.2.0`, `torch==2.15.0`.
- Scratch Stage 0 venv (`stage0_venv` in artifact scratch dir): `liteparse==2.23.4` (`cp310-abi3-win_amd64.whl`), zero `protobuf` dependency.
- Downloaded `ocria-nano@1.5.0` weights in `C:\Users\akash s.m\AppData\Local\liteparse\models\ocria-nano` (`77.6 MB`, SHA-256 verified via `lit models pull ocria-nano --from ...`).

---

## 4. What Stage 0 Revealed That the Work Order Did Not Anticipate

1. **`LiteParse.is_complex()` classifies born-digital RBI circulars as `needs_ocr=True` due to the RBI logo:**
   Running `LiteParse().is_complex()` returned:
   - `rbi_msme_amendment_2026.pdf`: **`2/2` pages `needs_ocr=True`** — page 1 `reasons=['embedded-images']` (`image_coverage=0.0042, text_length=1486, text_coverage=0.2783`), page 2 `reasons=['sparse-text', 'embedded-images']` (`image_coverage=0.0027`)
   - `rbi_ucb_credit_facilities_2026.pdf`: **`3/3` pages `needs_ocr=True`** — `reasons=['embedded-images']` (`image_coverage=0.0052`)
   - `rbi_msme_master_direction_2026.pdf`: `2/15` pages `needs_ocr=True` — p1 `['embedded-images']` (`0.013`), p13 `['sparse-text']`
   - `kvb_msme_policy.pdf`: `2/25` pages `needs_ocr=True` — p1 (`0.0493`), p25 (`0.5966`)
   - `rbi_msme_amendment_2026_scanned.pdf`: `2/2` pages `['scanned']` (`full_page_image=True`)
   Consequence: invoking `LiteParse()` naively on a born-digital RBI circular triggers OCR on logo pages (which took **`95.96 s`** on the 2-page amendment before `ocria-nano` was pulled), violating **P158** (*"Born-digital RBI PDF -> Every page `needs_ocr: false`, text route, no OCR invoked"*) unless inline small logos on text-dense pages (`text_coverage > threshold` & `image_coverage < threshold`) are filtered at routing time.
2. **Upstream bug in `LiteParse.get_config()` (`liteparse==2.23.4`):** Calling `parser.get_config()` raises `AttributeError: 'builtins.PyLiteParseConfig' object has no attribute 'keep_clipped_text'` (`parser.py:1045`), whereas `parser._native.config` exposes all attributes cleanly.
3. **HuggingFace CDN download reliability on Windows:** `lit models pull ocria-nano` repeatedly dropped HTTPS connections (`error sending request for url ...`) and required fetching the 21 package files with retries and passing `--from <local_dir>` to `lit.exe models pull ocria-nano` for SHA-256 verification.
4. **Devanagari ToUnicode glyph behaviour (`LiteParse` PDFium vs `PyMuPDF` vs `ocria-nano`):** On page 1 of `rbi_msme_amendment_2026.pdf`, LiteParse PDFium extracted `'भारतीय \uFFFDरज़वर्बैंक'` (`\uFFFD` replacement char), while current `PyMuPDF` extracted `'भारतीय įरज़वर् बैंक'` (`PyMuPDF contains U+FFFD: False`, emitting U+012F `'į'` instead of `\uFFFD` from the source PDF's malformed ToUnicode CMap). Neither native extractor decodes that header glyph cleanly (`ocria-nano` on the scanned variant read `'भारतीय रिज़र्व बैंक'`).

---

## 4A. Supplementary Stage 0 Evidence (`E1`–`E3`)

### E1 — Raw Repo Cleanliness & `.venv` Verification Output

Executed on branch `ingestion/liteparse` (`HEAD` at `d24861f`), confirming earlier exit code `1` came solely from `pip show liteparse` reporting `liteparse` is absent from `.venv`:

```text
=== E1 ===
?? docs/liteparse-ingestion-report.md
--- DIFF STAT ---
--- PIP SHOW LITEPARSE ---
WARNING: Package(s) not found: liteparse
EXIT=1
```

(`git status --porcelain` shows only untracked `docs/liteparse-ingestion-report.md`; `git diff --stat d24861f -- src tests scripts pyproject.toml` returned zero bytes.)

### E2 — Location & Full Source of `stage0_probe.py`

`stage0_probe.py` was written and kept **outside the repository tree** (`src/`, `tests/`, `scripts/` untouched) at:
`C:\Users\akash s.m\.gemini\antigravity\brain\e71452b7-97bc-4af9-a7bc-895ebe3bd948\scratch\stage0_probe.py`

Full script source (verifying S0-1..S0-4):

```python
"""Standalone Stage 0 Offset Gate Probe (outside application src/)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from liteparse import LiteParse, models

REPO = Path(r"D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2")
RBI_AMEND = REPO / "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf"
RBI_AMEND_SCANNED = REPO / "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf"
KVB_POLICY = REPO / "tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf"
RBI_MD = REPO / "tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf"
RBI_UCB = REPO / "tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf"


def check_s02_reconstruction(label: str, res) -> None:
    pg0 = res.pages[0]
    for cname, cand, target in [
        ("empty_join(page)", "".join(it.text for it in pg0.text_items), pg0.text),
        ("space_join(page)", " ".join(it.text for it in pg0.text_items), pg0.text),
        ("newline_join(page)", "\n".join(it.text for it in pg0.text_items), pg0.text),
        ("empty_join(doc)", "".join(it.text for pg in res.pages for it in pg.text_items), res.text),
        ("space_join(doc)", " ".join(it.text for pg in res.pages for it in pg.text_items), res.text),
        ("newline_join(doc)", "\n".join(it.text for pg in res.pages for it in pg.text_items), res.text),
    ]:
        cb = cand.encode("utf-8")
        tb = target.encode("utf-8")
        print(
            f"  [{label}] {cname}: byte_equal={cb == tb}, "
            f"cand_bytes={len(cb)}, target_bytes={len(tb)}, delta={len(tb) - len(cb)}"
        )


def main() -> None:
    print("=== S0-0: INSTALLED MODELS ===")
    print(json.dumps([dataclasses.asdict(m) for m in models.list()], indent=2))

    # S0-1 & S0-2 on native PDF
    p_nat = LiteParse(ocr_enabled=False, extract_blocks=True, quiet=True)
    res_nat = p_nat.parse(RBI_AMEND)
    p0 = res_nat.pages[0]

    print("\n=== S0-1: THREE CONSECUTIVE RAW TextItem OBJECTS (native RBI amendment, p1) ===")
    items_json = [dataclasses.asdict(it) for it in p0.text_items[:3]]
    print(json.dumps(items_json, indent=2, ensure_ascii=False))
    offset_keys = [
        k
        for k in items_json[0]
        if any(tok in k.lower() for tok in ("start", "end", "offset", "char", "span", "idx", "index"))
    ]
    print("Offset keys present on TextItem:", offset_keys)

    print("\n=== S0-2: BYTE-EXACT RECONSTRUCTION CHECKS ===")
    check_s02_reconstruction("native_json", res_nat)

    # Also test output_format='text' and output_format='markdown' on native PDF
    for fmt in ("text", "markdown"):
        rf = LiteParse(ocr_enabled=False, output_format=fmt, quiet=True).parse(RBI_AMEND)
        check_s02_reconstruction(f"native_{fmt}", rf)

    # S0-3: Tabular RBI / KVB pages with OCRia-nano & native
    print("\n=== S0-3: TABULAR PAGE DELIMITER CHECK (LiteParse vs Track A baseline) ===")
    for label, pdf, pg_num, use_ocr in [
        ("rbi_md_p12_native", RBI_MD, 12, False),
        ("rbi_ucb_p3_native", RBI_UCB, 3, False),
        ("kvb_p25_ocria_nano", KVB_POLICY, 25, True),
    ]:
        for fmt in ("json", "markdown"):
            lp = LiteParse(
                ocr_enabled=use_ocr,
                ocr_backend="ocria-nano" if use_ocr else None,
                target_pages=str(pg_num),
                output_format=fmt,
                extract_blocks=True,
                quiet=True,
            ).parse(pdf)
            pg = lp.pages[0]
            tbl_blocks = [b for b in (pg.blocks or []) if b.kind in ("table", "grid_fallback")]
            md_str = pg.markdown if fmt == "markdown" else ""
            print(
                f"  [{label} | fmt={fmt}] text_len={len(pg.text)}, md_len={len(md_str)}, "
                f"text_pipes={pg.text.count('|')}, text_tabs={pg.text.count(chr(9))}, text_nl={pg.text.count(chr(10))}, "
                f"md_pipes={md_str.count('|')}, items={len(pg.text_items)}, "
                f"table_blocks={[(b.kind, len(b.header or []), len(b.rows or [])) for b in tbl_blocks]}"
            )
            if fmt == "json":
                print(f"    text preview: {pg.text[:260]!r}")
                check_s02_reconstruction(f"{label}_json", lp)
            else:
                print(f"    markdown preview: {md_str[:260]!r}")

    # S0-4: OCR confidence values across ocria-nano runs
    print("\n=== S0-4: OCR CONFIDENCE CHECK (ocria-nano) ===")
    for label, pdf, target in [
        ("rbi_amend_scanned", RBI_AMEND_SCANNED, None),
        ("kvb_p25_scanned_table", KVB_POLICY, "25"),
    ]:
        r_ocr = LiteParse(
            ocr_enabled=True,
            ocr_backend="ocria-nano",
            target_pages=target,
            quiet=True,
        ).parse(pdf)
        all_items = [it for pg in r_ocr.pages for it in pg.text_items]
        confs = [it.confidence for it in all_items]
        non_none = [c for c in confs if c is not None]
        print(
            f"  [{label}] items={len(all_items)}, non_none_confidence={len(non_none)}, "
            f"none_confidence={sum(1 for c in confs if c is None)}"
        )
        if non_none:
            print(
                f"    min={min(non_none):.6f}, max={max(non_none):.6f}, "
                f"mean={sum(non_none)/len(non_none):.6f}, exact_1.0_count={sum(1 for c in non_none if c == 1.0)}"
            )
        print("  Sample OCR TextItems (first 3):")
        print(json.dumps([dataclasses.asdict(it) for it in r_ocr.pages[0].text_items[:3]], indent=2, ensure_ascii=False))
        check_s02_reconstruction(f"{label}_ocr", r_ocr)


if __name__ == "__main__":
    main()
```

### E3 — Baseline Engine on KVB p25 & PyMuPDF `rbi_msme_amendment_2026.pdf` p1 Check

- **Track A KVB p25 OCR engine:** **`rapidocr`** (`mean_conf = 0.9883995102798415`, `nat_frags = 3`, `ocr_frags = 244`, `bucket = ocr_needed`, `reason = 'text-poor, image-dominated'`, yielding `2,462` chars / `2,466 B` with `185` `" | "` pipes and `60` newlines).
- **PyMuPDF on `rbi_msme_amendment_2026.pdf` p1:**
  ```text
  PyMuPDF raw first line: ' '
  PyMuPDF contains U+FFFD: False
  PyMuPDF native frag[0].text: 'भारतीय įरज़वर् बैंक'
  ```
  PyMuPDF does not emit `U+FFFD` (`False`), instead emitting `U+012F` (`'į'`) on that malformed PDF ToUnicode CMap glyph, whereas LiteParse PDFium emits `\uFFFD`.

---

## 5. Status of P150–P179 & Unexecuted Stages

- **Executed (Stage 0 only, isolated scratch env):** **P150 (`S0-1`) = FAIL**, **P151 (`S0-2`) = FAIL**, **P152 (`S0-3`) = FAIL on `pg.text`**, **P153 (`S0-4`) = Answered honestly (`0.828`–`0.999`, `exact_1.0_count=0` on `ocria-nano`)**.
- **Not Executed (halted cleanly before Stage 1 per Work Order §1.3 & Ruling §2):** **P154–P179** (`not_run_stage0_gate_failed`), including **Stages 1–4**, Paddle removal, Tesseract installation, router replacement, cascade wiring, synthetic/161-page runs, and full pytest suite rerun. No held-out evaluation (`rbi_pdf_v2`) was run (**P179 = 0 runs**).

---

## 6. Licence Note (§0.4)

- `liteparse` (`2.23.4`): **Apache-2.0**.
- `ocria-nano@1.5.0` weights (downloaded locally only in `%LOCALAPPDATA%\liteparse\models\ocria-nano`): **Modified Open RAIL-M** (commercial-revenue/funding threshold `$2M` and non-competing clause; commercial licence required above `$2M` or for competing OCR products).
- Nothing in `src/`, `pyproject.toml`, or `.venv` currently depends on `liteparse` or `ocria-nano`.

---

## 7. Next Decision Options (Awaiting Approval Before Resuming `ingestion/liteparse`)

If you still want to adopt `OCRia-nano-1.5` (and drop the Paddle dependency reference cleanly) despite `result.text` failing S0-1/S0-2:
1. **Option A — Ignore `LiteParse.parse().text` / `pg.text` and feed ordered `TextItem` objects directly into Track A's `TextFragment -> merge.join_text -> segment` pipeline** (using `LayoutBlock(kind="table")` / `LayoutCell` to recover `|` cell delimiters before `join_text`). Since Track A `join_text()` builds `full_text` deterministically from `TextFragment` objects and `segment()` computes exact `(char_start, char_end)` spans during assembly, `result.text` grid-projection padding is never used for grounding.
2. **Option B — Keep PyMuPDF native text extraction + existing Track A router/table extractor intact, and add `OCRia-nano-1.5` only as an `OcrEngine` backend (and/or replacement for `PaddleEngine`) inside `OcrCascade`**, leaving native Devanagari (`PyMuPDF`), table extraction (`find_tables()`), and deterministic `join_text`/`segment` character offsets untouched.
3. **Option C — Close `ingestion/liteparse` without merging and only clean the dead Paddle stubs (`src/docintel/ocr/paddle.py`)** on top of `integration/fix-round-2`.
