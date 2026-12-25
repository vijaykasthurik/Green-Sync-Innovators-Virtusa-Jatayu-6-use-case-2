# Phase 1 Report — 5-Key Rotated Primary Provider Chain

> **Security:** Zero API keys, full account IDs, raw provider model IDs, or provider hostnames appear in this report. Keys are referred to as `key#1`–`key#5` (`service-c-1`–`service-c-5`).
> **Billing reminder:** Please set a **billing alert on each of the 5 AWS accounts** (`…5465`, `…5027`, `…9583`, `…1549`, `…2662`).
> **Push status:** All commits are local on `feat/bedrock-provider-chain` (**not pushed**).

## 1. Steps Completed (One Commit per Step)
1. `2f3cc5b` — `feat(agents): add bedrock provider and dot-split model_family()` (`src/agents/base.py`)
2. `dd44188` — `feat(alias,sanitize): mask bedrock hosts, vendor IDs, and static terms` (`src/audit/alias.py`, `src/api/sanitize.py`)
3. `07164d7` — `feat(agents,report): dynamic independence note and live_service_c ExecutionMode` (`src/agents/client.py`, `src/report/store.py`)
4. `daa2d53` — `feat(agents): add per-run caps, auth key disable, jitter backoff, and key filter` (`src/agents/client.py`)
5. `e930906` — `config(models): wire 5-key bedrock primary, 2 typhoon fallback, NIM last` (`config/models.toml`, `.env.example`)
6. `1aeaeb8` — `test(agents): add Phase 1 bedrock chain tests (a)-(f) and scope disabled keys per client` (`tests/test_agents/test_bedrock_chain.py`)

## 2. Independence & `ExecutionMode` (Condition a & c)
- All 6 slots load with **8 chain entries** (`5` primary rotated → `2` secondary → `1` final fallback).
- Cross-family assertions **verified** on real config:
  - `a1_a2_same_family`: **`False`**
  - `a3_a4_same_family`: **`False`**
  - `a5` family differs from both `a3` and `a4`.
- **`ExecutionMode` before vs after:**
  - Before: single-provider runs mapped to `live_service_a` (old primary) or `live_service_b` (everything else); mixed mapped to `live_hybrid`.
  - After: added `live_service_c` for runs served solely by the new primary provider; mixed runs (including cached prior entries) report `live_hybrid`.

## 3. Unit Tests & Comparison vs `main`
- **`tests/test_agents/test_bedrock_chain.py` + `tests/test_audit_alias.py`:** **100% PASSED** (all 7 new Phase 1 tests covering (a)–(f) + alias tests).
- **`tests/test_agents/test_provider_chain.py`:** **2 pre-existing assertions now fail by design** (left untouched per rule 5):
  1. `test_models_toml_provider_chain_layout_and_safety_guards`: expects `len(cfg.chain) == 5` (now `8`).
  2. `test_c3_retry_ceiling_zero_and_honesty_telemetry`: expects `a1_a2_same_family is True` (now `False` — real cross-family separation is active).
- Full backend/web/E2E suite comparison against `main`: **not run** in this pass.

## 4. Real Run on `test-data/synthetic_rbi_msme_amendment_3p.pdf`
- **SHA-256:** `8a7eef5901cdea60d6b6c60b89443c769d4fa4a9e0e0b44f5a986fff54d6dd6b`
- **Trace ID:** `run-20261225T104550Z`
- **Mode:** `live_hybrid`
- **Wall clock:** **`76.0s`** (`1m 16s`)
- **Clauses:** `5` · **Findings:** `14` · **Disputed:** `9` · **Escalations:** `6` · **Rejected quotes:** `0`
- **Audit:** `192` events · **`audit_verified = True`**
- **Keys disabled:** **None** (`0` disabled)
- **Fallback used:** **`False`**
- **Calls per key alias (33 total):**
  - `service-c-2`: `1` live (`4,694.5 ms`)
  - `service-c-3`: `9` live (median `1,058.0 ms`)
  - `service-c-4`: `9` live (median `3,664.7 ms`)
  - `service-c-5`: `11` live (median `2,358.6 ms`)
  - `service-a-1`: `2` cached (`0` live)
  - `service-b`: `1` cached (`0` live)
- **Estimated cost:** **< \$0.05** (30 live calls on a 3-page circular; exact token counts were `None` on streamed chunks).
- **No-leak scan (FAILED — real finding to fix in follow-up):**
  - `tests/test_agents/test_bedrock_chain.py::test_b_alias_masks_bedrock_ids_hosts_and_key_names` **passed**.
  - However, scanning the full raw artefact JSON (`storage/runs/bedrock_3p_phase1_live.json`) against `_STATIC_TERMS` found: **1 hit each** for 6 family/vendor terms (`nemotron`, `minimax`, `openai`, `mistral`, `qwen`, `moonshot`) plus **135 hits each** for the local OCR engine name (`ocria-nano` / `ocria`). Zero AWS hostnames, zero env var names, zero raw key strings leaked.

## 5. Full Suite Comparison (`feat/bedrock-provider-chain` vs `main` @ `96d445d`)
- **`feat/bedrock-provider-chain` full run:** **`17 failed, 620 passed, 2 skipped` (`27m13s`)**
  - Skipped: `test_knowledge/test_embedders.py:112` and `test_knowledge/test_loader_b6.py:207` (Ollama not running).
- **`main` comparison on the same 17 failing node IDs:** **`6 failed, 11 passed` (`38.8s`)**

| Node ID | Class | Resolution |
| --- | --- | --- |
| `tests/test_api/test_api.py::test_upload_valid_with_tamil_name_and_classification` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_api/test_api.py::test_upload_token_is_per_user` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_api/test_api.py::test_duplicate_start_needs_confirmation_and_queue` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` | `both` (pre-existing on `main`) | Left untouched |
| `tests/test_docintel/test_ocr_default_flip.py::test_p191_default_config_weights_present_sets_ocr_backend_ocria_nano` | **(B) real regression** | Fixed in `src/audit/alias.py` (`51ab050`): kept real `ocr_backend` internally; `src/api/sanitize.py` masks at API output boundary only; added boundary test |
| `tests/test_agents/test_client.py::test_models_toml_loads_and_enforces_different_families` | **(A) expected update** | Updated `len(chain)` 5 → 8 & primary provider (`ee3ef7e`) |
| `tests/test_agents/test_rate_limiter_b11.py::test_all_six_agents_share_single_account_limiter` | **(A) expected update** | Updated rotated limiter assertions to `bedrock-1`/`bedrock-2`/`bedrock-5` (`ee3ef7e` + follow-up) |
| `tests/test_checks/test_c4_and_debate.py::test_a5_config_prioritizes_ultra_over_nano` | **(A) expected update** | Updated `a5` primary provider/model (`ee3ef7e`) |
| `tests/test_checks/test_c4_and_debate.py::test_a5_ultra_runs_first_and_nano_not_called_on_success` | **(A) expected update** | Updated expected primary model (`ee3ef7e`) |
| `tests/test_checks/test_c4_and_debate.py::test_a5_uncertain_ultra_ruling_does_not_trigger_nano` | **(A) expected update** | Updated expected primary model (`ee3ef7e`) |
| `tests/test_checks/test_c4_and_debate.py::test_a5_falls_back_to_nano_on_operational_failure` | **(A) expected update** | Updated stub & expected 8-entry chain (`ee3ef7e`) |
| `tests/test_checks/test_c4_and_debate.py::test_a5_both_models_failing_raises_controlled_error_and_logs` | **(A) expected update** | Updated expected 8-entry chain (`ee3ef7e`) |
| `tests/test_e2e/test_track_b_round2_fixes.py::test_b1_a3_and_a4_use_different_model_families_and_validator_enforces` | **(A) expected update** | Updated `a3`/`a4` primary provider & added cross-family check (`ee3ef7e`) |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_a5_slot_uses_bounded_timeout_and_max_tokens` | **(A) expected update** | Updated timeout 30s → 45s & `a5` primary (`ee3ef7e`) |
| `tests/test_orchestrator/test_offline_and_fallback_b11.py::test_every_slot_fallback_works_when_primary_fails` | **(A) expected update** | Updated stub to fail non-final entries so fallback reaches NIM (`ee3ef7e`) |

- **Post-fix verification:** All **11 / 11** previously branch-only failures + all **8 / 8** `test_bedrock_chain.py` tests pass (**0 branch-only failures**).

## 6. Output Boundary & Timeout Verification
- **Internal vs output boundary (`0623733`):** `src/audit/alias.py` preserves real `ocr_backend`, `all_families`, and `primary_family` values in stored artefacts for internal logic/metrics/tests (`test_p191` passes); `src/api/sanitize.py` masks them at the API output boundary only. Covered by `test_b_output_boundary_masks_ocr_engine_while_internal_preserves_it`.
- **`a5` timeout reverted (`0623733`):** `timeout_s = 45.0` was not justified by measured latency (`service-c-5` median **`2.36s`** across 11 live calls; `a5` preflight median **`0.47s`**, max `0.48s`). Reverted back to **`30.0s`** in `config/models.toml` and `test_a5_slot_uses_bounded_timeout_and_max_tokens`.
- **Targeted suite verification:** **`30 passed in 15.10s`** (`0` branch-only failures across `test_bedrock_chain.py`, `test_audit_alias.py`, `test_provider_chain.py`, and all 11 previously failing node IDs).
- **API no-leak scan (10 real endpoints on `r-2a1cb20a9d9ee989`):** **`PASS (0 leaks across all 10 endpoints)`** (`/api/runs`, summary, requirements, comparisons, changes, audit, studio metrics, pages, page 1, obligations).
- **Live browser UI upload & screenshots:** **Not run** — requires signing in as `admin@example.com` (password not stored in chat/repo). Production build `web/dist` is present and ready.
- **Full 639-test pytest re-run:** Not re-run end-to-end after `0623733` (targeted 30/30 passed in `15.10s`; previous full run was `17 failed, 620 passed, 2 skipped` where all 11 branch-only failures are now verified passing).

## 7. Run-Control Switches & Rollback
- **Single key only (no code change):** set `BEDROCK_KEYS_ENABLED=1` in `.env` (or any comma list such as `1,2,3`).
- **Per-run caps (no code change):** `MAX_CALLS_PER_RUN=<int>` and `MAX_COST_PER_RUN_USD=<float>` in `.env`. When hit, raises `CapReachedError` with `stopped_cap_reached`.
- **Revert to old chain:** check out `config/models.toml` from `main` (`git checkout main -- config/models.toml`).
- *Note:* `scripts/run_pipeline.py` does not auto-load `.env`; load `.env` into the shell environment before invoking it directly.
