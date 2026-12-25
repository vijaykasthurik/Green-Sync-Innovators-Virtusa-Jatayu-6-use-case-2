"""Write the two specimens the whole-product run uses: a bank policy and a circular, two pages each.

    python scripts/make_specimen_pair.py [out_dir]

The same text always gives the same bytes. The recorded AI answers in the same folder belong
to those bytes, so after changing the text here, record them again (see the README there).

What each clause of the circular is for:
  2  a money limit of Rs. 20 lakh. The live collateral rule asks for collateral below that, so
     circular and rule differ. The policy already says Rs. 20 lakh, so policy and rule have drifted
  3  acknowledgement within three working days. The policy allows seven, so circular and policy
     differ. No rule covers it
  4  an obligation with its own effective date
  5  says "shall", but binds the regulator and not the bank: the coverage check must raise it
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.make_test_circular import build

OUT = Path(__file__).resolve().parents[1] / "tests/fixtures/specimen_pair"

CIRCULAR = (
    """CENTRAL BANKING AUTHORITY (SPECIMEN)

RBI/2026-27/9998 (specimen number)
DOR.MSE.REC.57/21.04.048/2026-27

December 21, 2026

To all Scheduled Commercial Banks

Credit to Micro and Small Enterprises (Security, Service and Charges) Directions, 2026

**1. Background**
The Authority has reviewed how banks serve units in the micro and small enterprises (MSE) sector. \
Practice differs between lenders on security, on the time taken to answer an applicant and on what \
a borrower is told about charges. The directions below are issued under its general powers.

**2. Security for small loans**
Banks shall not obtain collateral security for loans up to Rs. 20 lakh \
extended to units in the MSE sector.

**3. Acknowledgement of applications**
Banks shall issue a written acknowledgement to every MSE loan applicant within three working days \
of receiving the application.""",
    """**4. Statement of charges**
With effect from April 01, 2027, banks shall give every MSE borrower a written statement of all \
charges payable on a loan before the loan is sanctioned.

**5. Review**
The Authority shall review the working of these directions after one year, on the basis of the \
returns available to it.

**6. Questions**
These directions are issued for the information of banks. Questions about them are answered by the \
department named above.


Yours faithfully


(A. Specimen)
Chief General Manager""",
)

POLICY = (
    """SPECIMEN BANK LIMITED

Credit Policy for Micro and Small Enterprises (Specimen)

Version 3, approved by the Board on August 18, 2026

**1. Purpose**
This policy sets out how the bank lends to units in the micro and small enterprises (MSE) sector. \
It applies to every branch and to every officer who handles an MSE loan application.

**2. Collateral**
The bank shall not obtain collateral security for loans up to Rs. 20 lakh extended to units in the \
MSE sector.

**3. Acknowledgement of applications**
The branch shall issue a written acknowledgement to every MSE loan applicant within seven working \
days of receiving the application.""",
    """**4. Charges**
The branch shall give every MSE borrower a written statement of all charges payable on a loan \
before the loan is sanctioned.

**5. Pre-payment**
The bank shall not levy pre-payment charges on business loans to MSE borrowers.

**6. Records**
The branch shall keep a copy of every acknowledgement and every statement of charges with the loan \
file.

**7. Review of this policy**
The Board reviews this policy once a year.""",
)


def main(out: Path) -> None:
    for name, pages, title, issuer in (
        ("circular", CIRCULAR, "Credit to Micro and Small Enterprises Directions", "regulator"),
        ("policy", POLICY, "Credit Policy for Micro and Small Enterprises", "bank"),
    ):
        footer = f"Specimen written for software testing. Not issued by any {issuer}."
        build(out / f"specimen_{name}.pdf", pages, f"{title} (specimen)", footer)
    print(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
