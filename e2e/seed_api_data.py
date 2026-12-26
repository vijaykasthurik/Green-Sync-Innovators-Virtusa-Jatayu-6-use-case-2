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
    add_user("compliance@e2e.test", "Chitra Compliance", "compliance", pw)
    add_user("risk@e2e.test", "Rohan Risk", "risk", pw)
    add_user("it@e2e.test", "Isha IT", "it", pw)
    add_user("viewer@e2e.test", "Vera Viewer", "viewer", pw)
    # digital: started by the analyst -> any approver may decide
    _seed_run(data / "runs", "digital", "r-00000000000000d1", analyst["id"])
    # digital_with_policy: real run with reference bank policy + live rules (policy-vs-rule drift)
    _seed_run(data / "runs", "digital_with_policy", "r-00000000000000d2", analyst["id"])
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

    policy_pdf = pdfs / "kvb_msme_policy.pdf"
    jf2 = data / "runs" / "r-00000000000000d2" / "job.json"
    job2 = json.loads(jf2.read_text(encoding="utf-8"))
    job2["policy_included"] = True
    job2["worker_config"] = {
        **(job2.get("worker_config") or {}),
        "policy_pdf": str(policy_pdf),
        "policy_name": policy_pdf.name,
    }
    jf2.write_text(json.dumps(job2), encoding="utf-8")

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
    os.environ["ROLLOUT_MIN_STAGE_SECONDS"] = "0"
    config.get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from src.api.app import create_app
    from src.mockbank import seed as mockbank_seed
    from src.store.rules import RuleStore

    rule_id = "RULE-MSE-COLLATERAL-01"
    circular_id = "RBI-MSME-AMENDMENT-2026-8bc69adf"
    quote = (
        "Banks are mandated not to accept collateral security "
        "in the case of loans up to \u20b920 lakh"
    )
    quote_25 = (
        "Banks may, on the basis of good track record and financial position of the MSE units, "
        "increase the limit to dispense with the collateral requirement for loans up to "
        "\u20b925 lakh as per their internal policy."
    )

    def _login(tc: TestClient, email: str) -> str:
        r = tc.post("/api/auth/login", json={"email": email, "password": pw})
        assert r.status_code == 200, r.text
        return r.json()["csrf"]

    mockbank_seed.import_baseline(RuleStore(data / "rules.sqlite3"), actor="e2e-seed")
    with TestClient(create_app()) as tc:
        # 1) Create draft v8 + run backtest as analyst
        csrf = _login(tc, "analyst@e2e.test")
        r_draft = tc.post(
            f"/api/rules/{rule_id}/versions",
            headers={"X-CSRF-Token": csrf},
            json={
                "version": 8,
                "dsl": (
                    "IF borrower_class == 'MSE' AND facility_amount > 2000000 "
                    "THEN require_collateral = TRUE"
                ),
                "action": "require",
                "subject": "Collateral requirement for MSE credit facilities",
                "parent_version": 7,
                "source_circular": circular_id,
                "source_quote": quote,
            },
        )
        assert r_draft.status_code == 201, r_draft.text
        r_bt = tc.post(f"/api/backtest/{rule_id}/8", headers={"X-CSRF-Token": csrf})
        assert r_bt.status_code == 200, r_bt.text

        # 2) Start shadow as admin
        csrf = _login(tc, "admin@e2e.test")
        r_sh = tc.post(f"/api/shadow/{rule_id}/8/start", headers={"X-CSRF-Token": csrf})
        assert r_sh.status_code == 200, r_sh.text

        # 3) Sign all three Gate 2 legs
        for leg in ("compliance", "risk", "it"):
            csrf = _login(tc, f"{leg}@e2e.test")
            r_sg = tc.post(
                f"/api/gate2/{rule_id}/8/sign",
                headers={"X-CSRF-Token": csrf},
                json={"leg": leg, "decision": "approve"},
            )
            assert r_sg.status_code == 200, r_sg.text

        # 4) Seed 200 shadow-cohort decisions + user-1 decision (leave user-2..5 empty)
        csrf = _login(tc, "analyst@e2e.test")
        r_dec = tc.post(
            "/api/mockbank/decide",
            headers={"X-CSRF-Token": csrf},
            json={
                "rule_id": rule_id,
                "user_id": "user-1",
                "facility_amount": 1_000_000,
                "borrower_class": "MSE",
                "purpose": "business",
                "sector": "trade",
            },
        )
        assert r_dec.status_code == 200, r_dec.text
        for i in range(200):
            r_i = tc.post(
                "/api/mockbank/decide",
                headers={"X-CSRF-Token": csrf},
                json={
                    "rule_id": rule_id,
                    "customer_id": f"CUST-{i:06d}",
                    "facility_amount": (4 + i % 20) * 100_000,
                    "borrower_class": "MSE",
                    "purpose": "business",
                    "sector": "trade",
                },
            )
            assert r_i.status_code == 200, r_i.text

        # 5) Promote v8 into active rollout at stage 5% as admin
        csrf = _login(tc, "admin@e2e.test")
        r_st = tc.patch(
            f"/api/rollout/{rule_id}/stage",
            headers={"X-CSRF-Token": csrf},
            json={"stage": 5, "reason": "e2e seed active rollout"},
        )
        assert r_st.status_code == 200, r_st.text

        # 6) One more draft, backtested and signed by nobody: work waiting for every signer
        csrf = _login(tc, "analyst@e2e.test")
        r_open = tc.post(
            f"/api/rules/{rule_id}/versions",
            headers={"X-CSRF-Token": csrf},
            json={
                "version": 9,
                "dsl": (
                    "IF borrower_class == 'MSE' AND facility_amount > 2500000 "
                    "THEN require_collateral = TRUE"
                ),
                "action": "require",
                "subject": "Collateral requirement for MSE credit facilities",
                "parent_version": 8,
                "source_circular": circular_id,
                "source_quote": quote_25,
            },
        )
        assert r_open.status_code == 201, r_open.text
        r_bt = tc.post(f"/api/backtest/{rule_id}/9", headers={"X-CSRF-Token": csrf})
        assert r_bt.status_code == 200, r_bt.text
    print(f"seeded {data}")


if __name__ == "__main__":
    main(sys.argv[1])
