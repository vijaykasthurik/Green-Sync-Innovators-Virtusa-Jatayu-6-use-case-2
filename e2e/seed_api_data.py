"""Create an isolated API data dir for E2E: users + the two REAL recorded backend runs.

    python e2e/seed_api_data.py <data_dir>

Prints nothing secret; the E2E password comes from E2E_PASSWORD (default for local runs only).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def main(data_dir: str) -> None:
    data = Path(data_dir).resolve()
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    os.environ["API_DATA_DIR"] = str(data)
    from src.api import config

    config.get_settings.cache_clear()
    from src.api.users import add_user
    from tests.test_api.conftest import _seed_run

    pw = os.environ.get("E2E_PASSWORD", "e2e-password-123")
    analyst = add_user("analyst@e2e.test", "Asha Analyst", "analyst", pw)
    approver = add_user("approver@e2e.test", "Arun Approver", "approver", pw)
    add_user("approver2@e2e.test", "Bina Approver", "approver", pw)
    add_user("admin@e2e.test", "Admin User", "admin", pw)
    # digital: started by the analyst -> any approver may decide
    _seed_run(data / "runs", "digital", "r-00000000000000d1", analyst["id"])
    # scanned: started by approver -> that approver may not decide (maker-checker)
    _seed_run(data / "runs", "scanned", "r-000000000000005c", approver["id"])

    import hashlib
    import json

    import pymupdf

    pdfs = REPO / "tests" / "fixtures" / "track_a" / "pdfs"
    digital = (pdfs / "rbi_msme_amendment_2026.pdf").read_bytes()
    jf = data / "runs" / "r-00000000000000d1" / "job.json"
    job = json.loads(jf.read_text(encoding="utf-8"))
    job["sha256"] = hashlib.sha256(digital).hexdigest()  # re-uploading it shows "already checked"
    jf.write_text(json.dumps(job), encoding="utf-8")

    # Upload matrix files (work order §8.4) — generated, never committed.
    m = data / "matrix"
    m.mkdir()
    (m / "empty.pdf").write_bytes(b"")
    (m / "letter.docx.pdf").write_bytes(b"PK\x03\x04" + os.urandom(6000))
    (m / "corrupt.pdf").write_bytes(b"%PDF-1.7\n" + os.urandom(8000))
    doc = pymupdf.open()
    for i in range(12):
        doc.new_page().insert_text((72, 72), f"Page {i + 1}. Banks shall comply." * 4)
    (m / "locked.pdf").write_bytes(
        doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw12345", owner_pw="pw12345")
    )
    doc.close()
    shutil.copyfile(pdfs / "rbi_msme_amendment_2026_scanned.pdf", m / "சுற்றறிக்கை_परिपत्र.pdf")
    shutil.copyfile(pdfs / "rbi_prepayment_charges.pdf", m / "rbi_161_pages.pdf")
    shutil.copyfile(pdfs / "rbi_ucb_credit_facilities_2026.pdf", m / "non_rbi_style_ucb.pdf")
    shutil.copyfile(pdfs / "rbi_msme_amendment_2026.pdf", m / "duplicate.pdf")

    # Seed baseline rules and ONE mockbank application for user-1 only, leaving
    # user-2..user-5 in the honest "no decision available" state.
    os.environ["API_RUN_SUPERVISOR"] = "false"
    os.environ.setdefault("API_SECURE_COOKIES", "false")
    config.get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from src.api.app import create_app
    from src.mockbank import seed as mockbank_seed
    from src.store.rules import RuleStore

    mockbank_seed.import_baseline(RuleStore(data / "rules.sqlite3"), actor="e2e-seed")
    with TestClient(create_app()) as tc:
        r_login = tc.post("/api/auth/login", json={"email": "analyst@e2e.test", "password": pw})
        assert r_login.status_code == 200, r_login.text
        csrf = r_login.json()["csrf"]
        r_dec = tc.post(
            "/api/mockbank/decide",
            headers={"X-CSRF-Token": csrf},
            json={
                "rule_id": "RULE-MSE-COLLATERAL-01",
                "user_id": "user-1",
                "facility_amount": 1_000_000,
                "borrower_class": "MSE",
                "purpose": "business",
                "sector": "trade",
            },
        )
        assert r_dec.status_code == 200, r_dec.text
    print(f"seeded {data}")


if __name__ == "__main__":
    main(sys.argv[1])
