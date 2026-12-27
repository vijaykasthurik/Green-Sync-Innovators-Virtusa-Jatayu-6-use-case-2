"""Batch-ingest KVB policy corpus zip into PolicyStore (Postgres + local index/parse cache).

Usage:
    python -m scripts.ingest_policy_corpus --zip kvb-policy-corpus-2026-12-27.zip
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from scripts.run_pipeline import _load_embedder_from_config
from src.api.config import get_settings
from src.contracts.enums import DocType
from src.knowledge.index import HybridIndex
from src.knowledge.loader import load_policy
from src.knowledge.policy_store import PolicyStore, sha256_bytes

SARFAESI_FILENAME = "information-on-secured-assets-under-sarfaesi-act.pdf"
SCANNED_FILENAMES = {
    "certification-under-us-patriot.pdf",
    "kvb-corporate-cc-fair-practices-booklet.pdf",
}


def ingest_corpus(
    zip_path: Path,
    *,
    report_out: Path | None = None,
    single: int | None = None,
    no_layout_tables: bool = False,
) -> dict[str, Any]:
    load_dotenv()
    os.environ["OCR_ENABLE_PADDLE"] = "0"
    if no_layout_tables:
        from types import SimpleNamespace

        import pymupdf

        pymupdf.Page.find_tables = lambda self, *a, **kw: SimpleNamespace(tables=[])

    settings = get_settings()
    pstore = PolicyStore(settings.data_dir / "policy_store")
    embedder = _load_embedder_from_config() if single is not None else None

    with zipfile.ZipFile(zip_path) as zf:
        mnames = [n for n in zf.namelist() if n.endswith("manifest.csv")]
        if not mnames:
            raise FileNotFoundError(f"manifest.csv not found in {zip_path}")
        manifest_dir = str(Path(mnames[0]).parent)
        rows = list(csv.DictReader(io.StringIO(zf.read(mnames[0]).decode("utf-8-sig"))))

        # Row 41 shares credit-card-policy-corporate.pdf with Row 10.
        alt_titles_by_filename: dict[str, list[str]] = {}
        for row in rows:
            if row["status"] == "duplicate-of-part-1" and row["filename"]:
                alt_titles_by_filename.setdefault(
                    Path(row["filename"]).name, []
                ).append(row["title"])

        downloaded = [r for r in rows if r["status"] == "downloaded"]
        results: list[dict[str, Any]] = []

        for idx_num, row in enumerate(downloaded, 1):
            if single is not None and idx_num != single:
                continue
            rel = row["filename"].lstrip("/")
            zip_entry = f"{manifest_dir}/{rel}" if manifest_dir != "." else rel
            pdf_bytes = zf.read(zip_entry)
            sha = sha256_bytes(pdf_bytes)
            if sha != row["sha256"]:
                raise ValueError(
                    f"SHA mismatch for {rel}: expected {row['sha256']}, got {sha}"
                )

            fname = Path(rel).name
            title = row["title"].strip()
            entry, is_new = pstore.register_upload(
                pdf_bytes,
                name=title,
                filename=fname,
                uploaded_by="corpus-seed",
                make_active=True,
            )

            provenance = {
                "no": int(row["no"]),
                "category": row["category"],
                "title": title,
                "alternate_titles": alt_titles_by_filename.get(fname, []),
                "pdf_metadata_title": row["pdf_metadata_title"],
                "source_part": row["source_part"],
                "requested_url": row["requested_url"],
                "final_url": row["final_url"],
                "downloaded_at_ist": row["downloaded_at_ist"],
                "sha256": sha,
                "manifest_page_count": int(row["page_count"]) if row["page_count"] else None,
                "notes": row["notes"],
            }
            prov_path = pstore.policy_dir(sha) / "provenance.json"
            prov_path.write_text(
                json.dumps(provenance, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            pstore.append_event(sha, {"stage": "provenance", "status": "done", **provenance})

            pdf_path = pstore.pdf_path(sha)
            already_parsed = pstore.has_cached_parse(sha) and pstore.has_pg_parse(sha)
            if already_parsed:
                rec, reg = pstore.load_parse(sha)
                status = "cached"
                err = None
            elif single is None:
                import subprocess

                proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "scripts.ingest_policy_corpus",
                        "--zip",
                        str(zip_path),
                        "--single",
                        str(idx_num),
                    ],
                    capture_output=False,
                )
                has_parse = pstore.has_cached_parse(sha) and pstore.has_pg_parse(sha)
                if proc.returncode != 0 and not has_parse:
                    print(
                        f"[{idx_num:02d}/42] retrying {fname} with --no-layout-tables...",
                        flush=True,
                    )
                    proc = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "scripts.ingest_policy_corpus",
                            "--zip",
                            str(zip_path),
                            "--single",
                            str(idx_num),
                            "--no-layout-tables",
                        ],
                        capture_output=False,
                    )
                if (
                    proc.returncode == 0
                    and pstore.has_cached_parse(sha)
                    and pstore.has_pg_parse(sha)
                ):
                    rec, reg = pstore.load_parse(sha)
                    status = "parsed"
                    err = None
                else:
                    rec = None
                    reg = None
                    status = "error"
                    err = f"worker exited with code {proc.returncode}"
                    if not entry.error:
                        pstore.mark_parse_error(sha, err)
            else:
                try:
                    assert embedder is not None
                    rec, reg = load_policy(str(pdf_path))
                    if len(reg.clauses) == 0 and fname != SARFAESI_FILENAME:
                        err = "0 clauses extracted (refusing to record empty policy parse)"
                        pstore.mark_parse_error(sha, err)
                        pstore.append_event(
                            sha, {"stage": "error", "status": "error", "detail": err}
                        )
                        status = "error"
                    else:
                        idx = HybridIndex(
                            db_path=pstore.index_path(sha), embedder=embedder, rebuild=True
                        )
                        idx.add(reg, DocType.POLICY)
                        pstore.save_parse(
                            sha, rec, reg, embedding_backend=idx.embedding_backend
                        )
                        pstore.append_event(
                            sha,
                            {
                                "stage": "done",
                                "page": rec.page_count,
                                "status": "done",
                                "detail": (
                                    f"Parsed {rec.page_count} pages "
                                    f"into {len(reg.clauses)} clauses"
                                ),
                            },
                        )
                        status = "parsed"
                        err = None
                except Exception as exc:
                    err = f"{type(exc).__name__}: {exc}"
                    pstore.mark_parse_error(sha, err)
                    pstore.append_event(
                        sha, {"stage": "error", "status": "error", "detail": err[:300]}
                    )
                    rec = None
                    reg = None
                    status = "error"

            pages = rec.page_count if rec is not None else provenance["manifest_page_count"]
            ocr_pages = rec.ocr_page_count if rec is not None else None
            clauses = len(reg.clauses) if reg is not None else 0
            item = {
                "no": provenance["no"],
                "filename": fname,
                "title": title,
                "alternate_titles": provenance["alternate_titles"],
                "pdf_metadata_title": row["pdf_metadata_title"],
                "sha256": sha,
                "pages": pages,
                "ocr_pages": ocr_pages,
                "clauses": clauses,
                "is_scanned_test": fname in SCANNED_FILENAMES,
                "is_sarfaesi_disclosure": fname == SARFAESI_FILENAME,
                "one_clause_multi_page": bool(clauses == 1 and (pages or 0) > 1),
                "status": status,
                "error": err,
            }
            results.append(item)
            print(
                f"[{idx_num:02d}/42] {fname}: {status} "
                f"| pages={pages} ocr={ocr_pages} clauses={clauses}",
                flush=True,
            )

    summary = {
        "total_downloaded": len(results),
        "parsed_or_cached": sum(1 for r in results if r["status"] in ("parsed", "cached")),
        "errors": [r for r in results if r["status"] == "error"],
        "one_clause_multi_page": [r for r in results if r["one_clause_multi_page"]],
        "scanned_tests": [r for r in results if r["is_scanned_test"]],
        "items": results,
    }
    if report_out is not None:
        report_out.parent.mkdir(parents=True, exist_ok=True)
        report_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--zip", required=True, type=Path)
    ap.add_argument("--report", type=Path, default=None)
    ap.add_argument("--single", type=int, default=None)
    ap.add_argument("--no-layout-tables", action="store_true")
    args = ap.parse_args()
    summary = ingest_corpus(
        args.zip,
        report_out=args.report,
        single=args.single,
        no_layout_tables=args.no_layout_tables,
    )
    print(
        f"DONE: {summary['parsed_or_cached']}/{summary['total_downloaded']} ok, "
        f"errors={len(summary['errors'])}, "
        f"one_clause_multi_page={len(summary['one_clause_multi_page'])}"
    )
    return 0 if not summary["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
