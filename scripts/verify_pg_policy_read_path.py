import json
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

from src.db.stores.factory import get_stores

load_dotenv(".env")
BASE = "http://127.0.0.1:8010"
client = httpx.Client(base_url=BASE, timeout=180.0)

for _ in range(10):
    r = client.get("/api/health")
    if r.status_code == 200:
        break
    print("health retry:", r.status_code, r.text[:200], flush=True)
    time.sleep(1.0)
assert r.status_code == 200, f"health failed: {r.status_code} {r.text}"
print("health:", r.json(), flush=True)

lr = client.post(
    "/api/auth/login",
    json={"email": os.environ["E2E_EMAIL"], "password": os.environ["E2E_PASSWORD"]},
)
assert lr.status_code == 200, f"login failed: {lr.status_code} {lr.text}"
ljson = lr.json()
csrf = (
    client.cookies.get("csrf_token")
    or client.cookies.get("csrf")
    or ljson.get("csrf_token")
    or ljson.get("csrf")
    or ""
)
headers = {"X-CSRF-Token": csrf} if csrf else {}
print("login: OK, csrf len:", len(csrf), "cookie keys:", list(client.cookies.keys()), flush=True)

rr = client.get("/api/reference")
print("reference status:", rr.status_code, flush=True)
if rr.status_code == 200:
    ref = rr.json()
    items = ref.get("items") or []
    print("reference keys:", list(ref.keys()), flush=True)
    for it in items:
        if it.get("kind") == "policy" or "policy" in str(it).lower():
            print("reference policy item:", it, flush=True)
    if not items and "policy" in ref:
        print("reference policy:", ref["policy"], flush=True)

pdf_path = Path("test-data/synthetic_rbi_msme_amendment_3p.pdf")
# Step 1: upload PDF via /api/uploads
with pdf_path.open("rb") as fh:
    up = client.post(
        "/api/uploads",
        files={"file": (pdf_path.name, fh, "application/pdf")},
        headers=headers,
    )
if up.status_code in (200, 201):
    up_data = up.json()
    print("upload response:", up_data, flush=True)
    fid = (
        up_data.get("token")
        or up_data.get("file_id")
        or up_data.get("upload_id")
        or up_data.get("id")
    )
    sr = client.post(
        "/api/runs", data={"upload_token": fid, "allow_duplicate": "true"}, headers=headers
    )
else:
    print("uploads returned:", up.status_code, up.text[:300], flush=True)
    with pdf_path.open("rb") as fh:
        sr = client.post(
            "/api/runs",
            files={"file": (pdf_path.name, fh, "application/pdf")},
            headers=headers,
        )

assert sr.status_code in (200, 201, 202), f"start failed: {sr.status_code} {sr.text}"
run_data = sr.json()
run_id = run_data.get("run_id") or run_data.get("id")
print("started run_id:", run_id, flush=True)

t0 = time.perf_counter()
sse_events = 0
last_type = None
with client.stream("GET", f"/api/runs/{run_id}/events", timeout=300.0) as evs:
    for line in evs.iter_lines():
        if line.startswith("data:"):
            sse_events += 1
            try:
                ev = json.loads(line[5:].strip())
                last_type = ev.get("type") or ev.get("event")
                if last_type in ("analysis_done", "run_failed", "failed"):
                    print(
                        f"SSE terminal: {last_type} after {sse_events} events ({time.perf_counter() - t0:.2f}s)",
                        flush=True,
                    )
                    break
            except Exception:
                pass

wall_s = time.perf_counter() - t0
print(
    f"run done: run_id={run_id} wall_s={wall_s:.2f}s sse_events={sse_events} last={last_type}",
    flush=True,
)

stores = get_stores()
job = stores.runs.get_job(run_id)
art = stores.runs.get_artifact(run_id) or {}
print(
    "job status:",
    job.get("status"),
    "policy_included:",
    (job.get("reference") or {}).get("policy_included"),
    "policy_sha:",
    str((job.get("reference") or {}).get("policy_sha"))[:12],
    flush=True,
)
audit_events = stores.audit.list_events(trace_id=run_id)
pol_ev = [e for e in audit_events if e.get("action") in ("policy_cache_hit", "policy_cache_stored")]
print(
    "audit policy events:", [(e["action"], e["outcome"], e["payload"]) for e in pol_ev], flush=True
)
ver = stores.audit.verify_chain(trace_id=run_id)
print("audit verify:", ver, flush=True)
intents = art.get("change_intents") or []
print("change_intents count:", len(intents), flush=True)
for ci in intents:
    print(
        " -",
        ci.get("intent_id"),
        ci.get("kind"),
        ci.get("source_clause_id"),
        "->",
        ci.get("target_id") or ci.get("policy_section_id") or ci.get("rule_id"),
        flush=True,
    )
pdir = Path("storage/api/policy_store")
print("local policy_store exists?", pdir.exists(), flush=True)
if pdir.exists():
    print(
        "local policy_store contents:",
        [str(p.relative_to(pdir)) for p in pdir.rglob("*") if p.is_file()],
        flush=True,
    )
