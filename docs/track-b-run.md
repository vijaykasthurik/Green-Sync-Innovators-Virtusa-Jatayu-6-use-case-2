# Track B Blind Measurement Run Report

**Run ID:** `trackb-meas-20261207T070232Z`  
**Branch / HEAD:** `track-b/fix-layer3-flow` @ `b029db1a4baa2d9a0c8eb498dcfb21b3a31e2ff8`  
**Registry Source:** `synthetic` (`tests/fixtures/registries/kvb_msme_policy_synthetic.registry.json`, `rbi_prepayment_charges_synthetic.registry.json`)  
**Run Mode:** `MIXED` (`6` LLM calls, `6` cache hits, `0` HTTP `429`s, `0.07s` wall-clock on cached E2E)

---

## Group 1 — Model Identity & Isolation

| Slot | Configured | Resolved at Call Time | Family | Temp | Fallback |
|---|---|---|---|---:|---|
| `a1` | `minimaxai/minimax-m3.1-flash` | `minimaxai/minimax-m3.1-flash` | `minimaxai` | `0.0` | `mistralai/mistral-large-4-1t-a52b` |
| `a2` | `moonshotai/kimi-k3.1-pro` | `nvidia/nemotron-3-ultra-550b-a55b` *(fallback)* | `nvidia` | `0.0` | `nvidia/nemotron-3-ultra-550b-a55b` |
| `a5` | `nvidia/nemotron-3-ultra-550b-a55b` | `nvidia/nemotron-3-ultra-550b-a55b` | `nvidia` | `0.0` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` |
| `mid` | `minimaxai/minimax-m3.1-flash` | `minimaxai/minimax-m3.1-flash` | `minimaxai` | `0.0` | `nvidia/nemotron-3.5-lightning-30b-a3b` |

- **`a1_a2_same_family`:** `false` (`minimaxai` vs `nvidia`, though `a2` fell back to the same model ID as `a5`).
- **`pack_byte_identical`:** `true` (`diff`: `null`).
- **Pack coverage:** `2` / `2` clauses (`pack_covers_full_set: true`).
- **Banned tokens in pack JSON:** `[]` (none).
- **Scope enforcement:** `ScopeViolation` raised when requesting A2 payload with an A1 span in scope.

---

## Group 2 — Checks (`C1`, `C3`, `C4`)

- **C1 Coverage:** `grounded_a1 = 8`, `rejected_a1 = 0`, `grounded_a2 = 6`, `rejected_a2 = 0`, `ran_on_a2 = true`, `retries_after_rejection = 0`.
- **C1 Variants:** `exact: true`, `whitespace: true`, `lowercase: false`, `dash: false`, `reworded: false`.
- **C3 Normalisation:** `identical_sets_agree: true`, `lakh_vs_grouped_agree: true`, `7.5 lakh canonical: 750000.0`, `20L vs 25L conflict: true`, `extra_obligation_detected: true`, `retry_ceiling_observed: 2`.
- **C4 Probes:**
  - Missing field (`offers_cgtmse_cover`): `UNKNOWN`, `missing_fields: ["offers_cgtmse_cover"]`, `evaluated_with: {}`.
  - Injection (`__import__('os').system('ls')`): `UnsafePredicateError: Disallowed AST node: Call`.
  - OCR obligation: `applicability: "TRUE"`, `requires_human_verification: true`, `can_auto_pass: false`.

---

## Group 3 — Pipeline & Document Results

- **Documents available:** Only `rbi_prepayment_charges_synthetic.registry.json` (`synthetic`); no Track A real registries, UCB circular registry, or rasterised MSME amendment registry exist in `tests/fixtures/registries/`.
- **Live E2E Outcome (`rbi_prepayment_charges_synthetic`):** Halted at Layer 3 (`pipeline_halted`) after `2` C3 retries due to real A1/A2 disagreement (`only_in_a1 = 3`, `only_in_a2 = 2`, `agreement_rate = 0.0`). Consequently:
  - `obligations_extracted = 0`, `conflicts_found = 0`, `change_intent_count = 0`, `findings_count = 0`, `debate.ran = false`.
  - P14 conflict probe under live NIM also halted at Layer 3 before reaching Layer 5 (`conflict_blocked_change_intent = false`).

---

## Group 4 — Governance, Index, Operations & Deltas

- **HybridIndex:** `SQLite FTS5 + vector RRF`, `ollama:bge-m3` (`local`), `load_policy()` raised `DocIntelError` (`layer2_unavailable`), top-3 for `"collateral free loan limit"`: `SYNTHETIC-KVB-MSME-2026::para-9::c` (`0.0328`), `para-9::h` (`0.0161`), `page-25::table` (`0.0159`).
- **Governance:** Decision 1 (`1` event) and Decision 2 (`1` event) separate; correction created `version=2` and appended gold entry; `verify_chain()` `True` before tamper, `False` after tamper; `UPDATE`/`DELETE` blocked by SQLite triggers `trg_audit_no_update` / `trg_audit_no_delete`.
- **Operations & Offline:** `0` HTTP `429`s, `account_wide` limiter, `--mode replay` completed with `0` external calls and output matching online (`true`).
- **Maker-Checker Deltas:**

| Metric | Before | After |
|---|---:|---:|
| `agreement_rate` | `1.0` | `0.0` |
| `only_in_a1` | `0` | `3` |
| `only_in_a2` | `0` | `2` |
| `retries_used` | `0` | `2` |
| `escalations` | `0` | `1` |

- **A1 Gold-Set Benchmark (P21):** `run_id = b10-real-a1-20261207T070301Z`, `Precision = 1.0`, `Recall = 1.0`, `F1 = 1.0`, `Threshold Exact-Match = 1.0 (5/5)`, `moved_since_last_run = false` (vs `b10-real-a1-20261206T154942Z`).

Full machine-readable output is saved in [track_b_run.json](file:///D:/Virtusa/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2/storage/track_b_run.json).
