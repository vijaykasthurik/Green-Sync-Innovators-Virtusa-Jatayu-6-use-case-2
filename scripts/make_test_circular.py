"""Write the two-page test circular used by the end-to-end test.

    python scripts/make_test_circular.py [out.pdf]

The same text always gives the same bytes. The recorded AI answers next to the PDF belong to those
bytes, so after changing the text here, record them again (see tests/fixtures/test_circular/README).

What each clause is for:
  2  an obligation with a money limit, against the live collateral rule in the rule store
  3  an obligation with a time limit and no money
  4  an obligation with its own effective date
  5  says "shall", but binds the regulator and not the bank: the coverage check must raise it
"""

from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "tests/fixtures/test_circular/test_circular.pdf"
FOOTER = "Specimen written for software testing. Not issued by any regulator."

PAGE_1 = """CENTRAL BANKING AUTHORITY (SPECIMEN)

RBI/2026-27/9999 (specimen number)
DOR.MSE.REC.41/21.04.048/2026-27

December 21, 2026

To all Scheduled Commercial Banks

Lending to Micro and Small Enterprises (Collateral, Acknowledgement and Charges) Directions, 2026

**1. Background**
Units in the micro and small enterprises (MSE) sector have told the Authority that lenders \
differ in what they ask for at the time of application. The Authority has looked at the practice \
of a number of banks and issues the directions below under its general powers.

**2. Collateral**
Banks shall not accept collateral security in the case of loans up to Rs. 15 lakh \
extended to units in the MSE sector.

**3. Acknowledgement of applications**
Banks shall give every loan applicant in the MSE sector a \
written acknowledgement within three working days of receiving the application."""

PAGE_2 = """**4. Disclosure of charges**
With effect from April 01, 2027, banks shall disclose to the \
borrower, in writing, all charges payable on a loan before the loan is sanctioned.

**5. Review**
The Authority shall review the working of these directions after one year, on the \
basis of the data available to it.

**6. Questions**
These directions are issued for the information of banks. Questions about them are answered by \
the department named above.


Yours faithfully


(A. Specimen)
Chief General Manager"""


PAGES = (PAGE_1, PAGE_2)
TITLE = "Lending to Micro and Small Enterprises Directions, 2026 (specimen)"


def build(
    out: Path, pages: tuple[str, ...] = PAGES, title: str = TITLE, footer: str = FOOTER
) -> None:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()  # A4
        y = 72.0
        for block in text.split("\n\n"):
            if block.startswith("**"):  # a clause heading, in bold like a printed circular's
                heading, block = block.split("\n", 1)
                page.insert_text((72, y + 12), heading.strip("*"), fontname="hebo", fontsize=11)
                y += 16
            box = pymupdf.Rect(72, y, 523, 760)
            left = page.insert_textbox(box, block, fontname="helv", fontsize=11, lineheight=1.35)
            assert left >= 0, "the text does not fit on the page"
            y = 760 - left + 10
        page.insert_text((72, 800), footer, fontname="helv", fontsize=8)
    dated = "D:20261221000000Z"
    doc.set_metadata({"title": title, "creationDate": dated, "modDate": dated})
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out, garbage=4, deflate=True, no_new_id=True)


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    build(target)
    print(target)
