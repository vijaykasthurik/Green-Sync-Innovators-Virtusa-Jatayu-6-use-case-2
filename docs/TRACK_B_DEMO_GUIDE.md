# Track B (Maadu) — Demonstration Guide

**Project:** Virtusa Jatayu Season 6 — Use Case 2 (*Regulatory Circular to Live Rule Engine*)  
**Directory:** `D:\Virtusa\Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2`

> **Prerequisites:** Virtual environment `.venv` active/available; for Demonstration 2 (`--mode live`), `.env` must contain a valid `NVIDIA_API_KEY`; for local BGE-M3 tests, Ollama must be running on `http://localhost:11434` with `bge-m3`.

---

## Demonstration 1 — Offline Deterministic Mode (`0` Network Calls)

```powershell
& ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode offline
```

### What Happens Stage by Stage
1. **Input Fingerprinting:** `TrackBOrchestrator` loads the synthetic RBI circular (`rbi_prepayment_charges_synthetic`), synthetic KVB profile (`synthetic_kvb_profile()`), and synthetic KVB policy into `HybridIndex`, computing deterministic `trace_id="tr-a25040793f0c"`.
2. **Layer 3 (`A1 -> C1 -> ContextPack -> A2 -> C3`):** Deterministic test-controlled adapters extract 2 obligations, `C1` grounds both exact quotes against `ClauseRegistry.find_quote()`, and `C3` confirms agreement (`0` retries).
3. **Layer 4 (`C4` & Conditional `A3 -> A4 -> A5`):** Evaluates applicability via restricted AST (`TRUE`) and runs debate on high-impact obligation `::ob-1`.
4. **Layer 5 (`HybridIndex -> C5 -> A6`):** Queries `HybridIndex` (`DocType.POLICY`), computes `C5` 3-way diff, flags `policy_vs_rule` **DRIFT**, and generates non-executable `ChangeIntent` records.
5. **Layer 6 & C6 Audit:** Persists `TrackBRunResult` to `RunStore` (`storage/runs/`) and verifies `AuditLog.verify_chain()`.

### Expected JSON Output
```json
{
  "trace_id": "tr-a25040793f0c",
  "mode": "offline_deterministic",
  "blocked": false,
  "verified_obligations": 2,
  "rejected_quotes": 0,
  "debates": ["tr-a25040793f0c::ob-1"],
  "findings": 2,
  "drift_findings": 2,
  "llm_calls": 0,
  "external_calls": 0,
  "cache_hits": 0,
  "audit_verified": true
}
```

---

## Demonstration 2 — Live NVIDIA NIM Mode

> **Quota Warning:** This command makes live API calls against `build.nvidia.com` using the configured NVIDIA NIM API key and consumes account-wide rate-limiter quota (~35 RPM cap).

```powershell
& ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode live
```

### What to Highlight
- **Model Selection (`config/models.toml`):** `a1` uses `minimaxai/minimax-m3.1-flash`, `a2` uses `moonshotai/kimi-k3.1-pro` (distinct family), `a5` uses `nvidia/nemotron-3-ultra-550b-a55b` (fallback `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`), and `mid` (`A3`/`A4`/`A6`) uses `minimaxai/minimax-m3.1-flash`, all at `temperature=0.0`.
- **Cache & External Call Accounting:** Every non-cached call is stored in `storage/llm_cache/` keyed by SHA-256 of `(slot, model, schema, system, user)`. On the recorded live run, `12` total LLM calls (`3` external calls + `9` cache hits) produced `2` verified obligations, `2` findings (`2` DRIFT), and `audit_verified: true`.

---

## Demonstration 3 — Physical Offline Replay

1. First run Demonstration 2 (`--mode live`) while online so the SHA-256 disk cache (`storage/llm_cache/`) is warm for the deterministic `trace_id`.
2. **Physically disconnect Wi-Fi and Ethernet** on the demonstration machine.
3. Run:

```powershell
& ".\.venv\Scripts\python.exe" -m scripts.track_b_e2e --mode replay
```

### How to Verify
- `trace_id` matches the live run for identical inputs.
- `"cache_hits": 12` and `"external_calls": 0` confirm zero external network requests.
- `"findings": 2`, `"drift_findings": 2`, and `"audit_verified": true` match the live run.

---

## Demonstration 4 — Streamlit Operations Console (`src/ui/app.py`)

Start the dashboard:

```powershell
& ".\.venv\Scripts\python.exe" -m streamlit run src/ui/app.py
```

### Walkthrough Using Actual Console Controls
1. **Populate or Load a Run:**
   - Click **`Run Sample Circular`** to execute the offline synthetic circular workflow, or select an existing run from **`Persisted Pipeline Run`** (populated by `RunStore` from `scripts/track_b_e2e.py`).
2. **Inspect Live Run Console & C6 Audit:**
   - Verify the header displays `trace_id`, `mode`, `elapsed_ms`, `C6 chain=VALID`, `Document Provenance`, and `Layer 3 Summary`.
3. **Inspect Findings, DRIFT, and PDF Provenance:**
   - Review the **Findings Dashboard** (sorted by risk score) and the dedicated **DRIFT** section (`policy_vs_rule`).
   - Select a finding to view its `Predicate` / `BankProfile` evidence, `Debate Transcript`, and the **PDF Provenance Highlight** (`PyMuPDF` PNG render at the exact `page` and `bbox`).
4. **Record Separate Gate 1 Decisions:**
   - Click **`Decision 1 · Accept Findings`** (persists `decision_1="accepted"` to `RunStore` and appends `gate1_decision_1_accept_findings` to `C6 AuditLog`).
   - Click **`Decision 2 · Authorise Phase 2`** (persists `decision_2="authorised"` as a separate `C6` event).
   - Optionally expand **`Route Correction (creates new version + gold-set case)`**, choose the wrong component, enter a corrected subject, and click **`Submit Correction`** to create a new obligation version and append to `tests/fixtures/gold/obligations.jsonl`.
