"""Studio read models over the REAL recorded runs (no external calls)."""

from __future__ import annotations

import re
import time

import pymupdf

from tests.test_api.conftest import PDFS, login

DIGITAL = "r-00000000000000d1"
SCANNED = "r-000000000000005c"


def _wait_pages(client, run, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = client.get(f"/api/studio/runs/{run}/pages").json()
        if r["ready"]:
            return r
        time.sleep(0.5)
    raise AssertionError("page diagnostics never became ready")


def test_metrics_are_real_or_null(client):
    login(client)
    m = client.get(f"/api/studio/runs/{SCANNED}/metrics").json()
    assert m["trace_id"] == "run-20261215T111635Z"
    assert m["obligations"] == 6 and m["verified"] == 0 and m["disputed"] == 6
    assert m["a1_a2_agreement_rate"] == 0.0 and m["obligations_compared"] == 6
    assert m["c1_total"] == 7 and m["c1_grounded"] == 7
    assert m["c2_total"] == 5
    assert m["coverage_flags"] == 1 and m["coverage_total_clauses"] == 8
    assert m["comparisons"]["circular_vs_policy"]["compared"] == 0
    sts = m["comparisons"]["circular_vs_policy"]["statuses"]
    assert (
        sum(sts.values()) == 6 and "compared" not in sts and sts["not_compared_missing_policy"] >= 5
    )
    assert m["comparisons"]["circular_vs_rule"]["differences"] > 0
    assert m["pages_total"] == 2 and m["ocr_pages"] == 2
    assert 0.98 < m["mean_ocr_confidence"] < 1.0
    assert m["page_routes"] == ["scanned", "scanned"]
    assert m["ocr_confidences"] and all(0 <= c <= 1 for c in m["ocr_confidences"])
    assert m["audit_verified"] is True and m["a1_a2_same_family"] is True
    assert m["calls_total"] == 24 and m["calls_live"] == 23
    assert {s["slot"] for s in m["slots"]} == {"a1", "a2", "a3", "a4", "a5", "mid"}
    assert all(s["model_id"] is None for s in m["slots"])
    assert all(re.fullmatch(r"Service [A-Z] · key \d+", a["alias"]) for a in m["aliases"])
    assert sum(m["debate_rulings"].values()) == 6
    assert m["ingestion_s"] is not None and m["llm_s"] is not None
    assert [s["stage"] for s in m["stages"]][:2] == ["read", "find"]


def test_trend(client):
    login(client)
    t = client.get("/api/studio/trend").json()
    assert {p["run_id"] for p in t} == {DIGITAL, SCANNED}
    assert all(p["obligations"] == 6 for p in t)


def test_page_diagnostics_match_backend_functions(client):
    from src.docintel.router import route
    from src.docintel.signals import measure

    login(client)
    table = _wait_pages(client, SCANNED)
    assert table["total"] == 2 and len(table["rows"]) == 2
    doc = pymupdf.open(PDFS / "rbi_msme_amendment_2026_scanned.pdf")
    sig = measure(doc[0])
    dec = route(sig, doc[0])
    row = table["rows"][0]
    assert row["bucket"] == dec.bucket.value.upper() == "OCR_NEEDED"
    assert row["reason"] == dec.reason == "image-only page"
    assert row["signals"]["char_count"] == sig.char_count == 0
    assert row["signals"]["image_coverage"] == sig.image_coverage
    assert row["width_pt"] == 612 and row["height_pt"] == 792
    d = client.get(f"/api/studio/runs/{SCANNED}/pages/1").json()
    assert d["fragment_list"] and all(f["source"] == "ocr" for f in d["fragment_list"])
    assert all(len(f["bbox"]) == 4 for f in d["fragment_list"])
    assert d["ocr_checks"][0]["gate_passed"] is True
    assert {t["name"] for t in d["thresholds"]} >= {"max_garble_ratio", "min_alnum_ratio"}
    dig = _wait_pages(client, DIGITAL)
    assert {r["bucket"] for r in dig["rows"]} == {"TEXT_ONLY"}


def test_page_image_is_png(client):
    login(client)
    r = client.get(f"/api/studio/runs/{SCANNED}/pages/1/image?dpi=60")
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert client.get(f"/api/studio/runs/{SCANNED}/pages/9/image").status_code == 404


def test_obligations_technical_view(client):
    login(client)
    obs = client.get(f"/api/studio/runs/{DIGITAL}/obligations").json()
    assert len(obs) == 6 and {o["status"] for o in obs} == {"DISPUTED"}
    o = obs[0]
    assert o["clause_id"].startswith("RBI-MSME-AMENDMENT-2026") and o["char_start"] is not None
    assert o["c1"] == "grounded" and o["c2"] in ("agree", "agree_no_threshold", "disagree")
    assert o["a1"] and o["a2"] and o["field_conflicts"]
    assert "model_used" not in o["a1"]
    assert o["bboxes"] and o["debate"]["ruling"]


def test_calls(client):
    login(client)
    calls = client.get(f"/api/studio/runs/{SCANNED}/calls").json()
    assert len(calls) == 24
    assert {c["slot"] for c in calls} == {"a1", "a2", "a3", "a4", "a5", "mid"}
    assert all(c["model_id"] is None for c in calls)


def test_page_review_ticks_persist(client):
    login(client)
    r = client.post(f"/api/studio/runs/{DIGITAL}/reviews", json={"page": 2, "reviewed": True})
    assert r.status_code == 200 and r.json()["pages"] == {"2": True}
    assert client.get(f"/api/studio/runs/{DIGITAL}/reviews").json()["pages"] == {"2": True}
    assert (
        client.post(
            f"/api/studio/runs/{DIGITAL}/reviews", json={"page": 9, "reviewed": True}
        ).status_code
        == 422
    )
    audit = client.get(f"/api/runs/{DIGITAL}/audit").json()
    assert any(a["action"] == "page_reviewed" for a in audit["user_actions"])


def test_studio_responses_hide_model_provider_and_keys(client):
    from src.api.sanitize import _secret_values, forbidden_terms

    login(client)
    _wait_pages(client, SCANNED)
    blob = "\n".join(
        client.get(p).text
        for p in [
            f"/api/studio/runs/{SCANNED}/metrics",
            "/api/studio/trend",
            f"/api/studio/runs/{SCANNED}/pages",
            f"/api/studio/runs/{SCANNED}/pages/1",
            f"/api/studio/runs/{SCANNED}/obligations",
            f"/api/studio/runs/{SCANNED}/calls",
        ]
    ).lower()
    hits = [
        t
        for t in forbidden_terms()
        if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", blob)
    ]
    assert not hits, hits
    for s in _secret_values():
        assert s.lower() not in blob


def test_show_model_ids_reveals_models_never_keys(client, monkeypatch):
    from src.api import config
    from src.api.sanitize import _secret_values

    monkeypatch.setenv("SHOW_MODEL_IDS", "true")
    config.get_settings.cache_clear()
    login(client)
    m = client.get(f"/api/studio/runs/{SCANNED}/metrics").json()
    assert m["show_model_ids"] is True and any(s["model_id"] for s in m["slots"])
    blob = client.get(f"/api/studio/runs/{SCANNED}/calls").text
    assert any(c["model_id"] for c in client.get(f"/api/studio/runs/{SCANNED}/calls").json())
    for s in _secret_values():
        assert s not in blob
