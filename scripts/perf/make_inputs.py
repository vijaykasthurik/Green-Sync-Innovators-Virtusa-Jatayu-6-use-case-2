"""Build the perf-measurement input PDFs (test inputs only; nothing here touches the pipeline).

    python scripts/perf/make_inputs.py <synthetic_3p.pdf> <rbi_prepayment_charges.pdf> <out_dir>

Writes:
  perf_3p.pdf      - the 3-page synthetic circular, unchanged (2 native pages + 1 scanned)
  perf_3p_ocr.pdf  - the same 3 pages rasterised at 200 dpi, so every page needs OCR
  perf_65p.pdf     - the first 65 pages of the 161-page prepayment-charges circular
                     (no 65-page circular exists in the workspace)
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pymupdf


def main() -> None:
    src3, src161, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(src3, out / "perf_3p.pdf")

    scanned = pymupdf.open()
    with pymupdf.open(src3) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            p = scanned.new_page(width=page.rect.width, height=page.rect.height)
            p.insert_image(p.rect, pixmap=pix)
    scanned.save(out / "perf_3p_ocr.pdf", deflate=True)

    part = pymupdf.open()
    with pymupdf.open(src161) as doc:
        part.insert_pdf(doc, from_page=0, to_page=64)
    part.save(out / "perf_65p.pdf", deflate=True)

    for f in sorted(out.glob("perf_*.pdf")):
        with pymupdf.open(f) as d:
            print(f"{f.name}: {d.page_count} pages, {f.stat().st_size} bytes")


if __name__ == "__main__":
    main()
