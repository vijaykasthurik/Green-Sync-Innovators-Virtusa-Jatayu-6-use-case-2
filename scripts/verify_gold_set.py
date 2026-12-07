"""Interactive CLI for human verification of genuine B10 gold-set candidates."""

import argparse
from pathlib import Path

from tests.eval.provenance import (
    DEFAULT_HISTORY_PATH,
    DEFAULT_MANIFEST_PATH,
    load_provenance_manifest,
    record_human_review,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Human verification CLI for B10 gold set")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--history", type=Path, default=DEFAULT_HISTORY_PATH)
    parser.add_argument("--list", action="store_true", help="List record statuses and exit")
    args = parser.parse_args()

    manifest = load_provenance_manifest(args.manifest)
    if args.list:
        counts = {"pending": 0, "approved": 0, "rejected": 0}
        for rec in manifest.records:
            counts[rec.review_status] += 1
            print(
                f"{rec.obligation_id} | {rec.document_id} | {rec.review_status} | "
                f"reviewer={rec.reviewer or '-'} | {rec.action} | {rec.subject}"
            )
        print(f"Totals: {counts}")
        return

    reviewer = input("Enter your reviewer name/ID: ").strip()
    if not reviewer:
        print("Aborted: reviewer identity is required.")
        return

    pending = [r for r in manifest.records if r.review_status == "pending"]
    if not pending:
        print("No pending records remaining.")
        return

    for rec in pending:
        print("\n" + "=" * 72)
        print(f"ID:       {rec.obligation_id} ({rec.document_id} — {rec.document_title})")
        print(f"Source:   {rec.source_url}")
        print(f"SHA-256:  {rec.source_sha256}")
        print(f"Section:  {rec.page_or_section}")
        print(f"Quote:    {rec.quote}")
        print(f"Action:   {rec.action} | Subject: {rec.subject}")
        print(f"Cond:     {rec.condition} | Threshold: {rec.threshold}")
        print(f"Except:   {rec.exceptions} | Effective: {rec.effective_date}")
        choice = input("Decision [a=approve / r=reject / s=skip / q=quit]: ").strip().lower()
        if choice == "q":
            break
        if choice == "s" or choice not in ("a", "r"):
            continue
        notes = input("Reviewer notes (optional): ").strip()
        decision = "approved" if choice == "a" else "rejected"
        updated = record_human_review(
            obligation_id=rec.obligation_id,
            decision="approved" if decision == "approved" else "rejected",
            reviewer=reviewer,
            notes=notes,
            manifest_path=args.manifest,
            history_path=args.history,
        )
        print(
            f"Saved {updated.obligation_id}: {updated.review_status} at {updated.verified_at_utc}"
        )


if __name__ == "__main__":
    main()
