import pymupdf

SRC = "tests/fixtures/pdfs/rbi_msme_amendment_2026.pdf"
DST = "tests/fixtures/pdfs/rbi_msme_amendment_2026_scanned.pdf"

src = pymupdf.open(SRC)
out = pymupdf.open()
for page in src:
    pix = page.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    p = out.new_page(width=page.rect.width, height=page.rect.height)
    p.insert_image(p.rect, pixmap=pix)
out.save(DST, deflate=True)
print(f"{DST}: {out.page_count} pages")
