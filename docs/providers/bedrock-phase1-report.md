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

## 5. Run-Control Switches & Rollback
- **Single key only (no code change):** set `BEDROCK_KEYS_ENABLED=1` in `.env` (or any comma list such as `1,2,3`).
- **Per-run caps (no code change):** `MAX_CALLS_PER_RUN=<int>` and `MAX_COST_PER_RUN_USD=<float>` in `.env`. When hit, raises `CapReachedError` with `stopped_cap_reached`.
- **Revert to old chain:** check out `config/models.toml` from `main` (`git checkout main -- config/models.toml`).
- *Note:* `scripts/run_pipeline.py` does not auto-load `.env`; load `.env` into the shell environment before invoking it directly.
