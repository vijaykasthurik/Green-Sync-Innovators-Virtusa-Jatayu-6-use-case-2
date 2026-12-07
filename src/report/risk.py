from datetime import UTC, date, datetime

from src.checks.c5_diff import DiffReport
from src.contracts.document import DocumentRecord
from src.contracts.obligation import Obligation


def score(
    ob: Obligation,
    diff: DiffReport,
    record: DocumentRecord | None = None,
    *,
    today: date | None = None,
) -> int:
    """Compute 0-100 risk score from penalty, customers affected, deadline, and gap size."""
    pts = 20

    # Penalty / action exposure
    if ob.action == "prohibit":
        pts += 20
    elif ob.action in ("require", "report"):
        pts += 15
    else:
        pts += 10

    # Customers affected heuristic
    subj = ob.subject.lower()
    if any(k in subj for k in ("mse", "msme", "retail", "borrower", "all")):
        pts += 15

    # Size of gap (drift and rule changes score highest)
    if diff.has_drift:
        pts += 20
    pts += min(15, 5 * (len(diff.circular_vs_rule) + len(diff.circular_vs_policy)))

    # Days to deadline
    if ob.effective_date is not None:
        ref = today or datetime.now(UTC).date()
        days = (ob.effective_date - ref).days
        if days <= 0:
            pts += 15
        elif days <= 7:
            pts += 12
        elif days <= 14:
            pts += 8
        elif days <= 30:
            pts += 4

    # Provenance risk floor
    if ob.has_ocr or (record is not None and record.is_scanned_doc):
        pts += 5

    return max(0, min(100, pts))
