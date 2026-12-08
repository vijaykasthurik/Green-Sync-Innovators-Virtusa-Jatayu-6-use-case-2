# Provider Chain Migration Report — OpenTyphoon + NVIDIA NIM Fallback

**Branch:** `integration/provider-chain` (branched from `integration/fix-round-1` @ `63fe8a3`)  
**Primary Provider / Model:** OpenTyphoon (`https://api.opentyphoon.ai/v1`) — `typhoon-v2.5-30b-a3b-instruct` (sole chat model returned by `GET /v1/models`; the remaining 6 catalog entries are OCR/ASR endpoints)  
**Fallback Provider:** NVIDIA NIM (`https://integrate.api.nvidia.com/v1`), last fallback only per slot  

---

> [!IMPORTANT]
> **Independence & Verification Honesty Notice (`a1_a2_same_family: true`, `a3_a4_same_family: true`)**  
> OpenTyphoon serves one chat model (`typhoon-v2.5-30b-a3b-instruct`). `a1`/`a2` maker-checker and `a3`/`a4` debate run on the same model family. Independent verification is reduced to prompt-level separation only.
>
> **Maker-Checker Delta Caveat (`agreement_implies_independent_confirmation: false`)**  
> `a1` and `a2` share the same underlying model family (`typhoon-v2.5-30b-a3b-instruct`); agreement between `a1` and `a2` is prompt-level consistency only and is **no longer evidence of independent confirmation**. Any rise in `obligation_agreement_rate` or reduction in `disputed_count` (or increase in `verified_only` metrics) on `rbi_pdf_v2` must **not** be reported as a verification quality improvement — it reflects two prompts executed on one model family.

---

## 1. Step 1 Baseline on `63fe8a3` (Pre-Switch NVIDIA NIM)

Captured on `63fe8a3` prior to branching (`storage/runs/fix_r1_baseline_summary.json`):

- **161-page Master Direction uncovered coverage (one-line measurement from `fix_r1_prepayment_conflicts.json`):** **`538`** of `987` clauses carried obligation-like language and produced no obligation (`0` extracted before halting under `349` HTTP 429s).

| Run | Doc(s) | Trace ID | Orchestrator Wall Clock (`s`) | Blocked | Verified / Disputed | Findings | Change Intents | `conflicts` (L3 Disagreements) | Debates | Escalations | Coverage (`total` / `with_obs` / `uncovered_with_lang`) | LLM Calls (`cache` / `live`) | HTTP 429s | `a1_a2` / `a3_a4` Same Family |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `R1+R4` | `rbi_msme_amendment_2026.pdf` + `kvb_msme_policy.pdf` | `run-20261208T112852Z` | `893.01` | `False` | `3` / `3` | `6` | `6` | `3` (`0` regulatory) | `3` | `1` | `6 / 4 / 0` | `30` (`12` / `18`) | `0` | `False` / `False` |
| `R2` | `rbi_ucb_credit_facilities_2026.pdf` | `run-20261208T184210Z` | `2402.47` | `False` | `5` / `6` | `11` | `0` | `6` (`0` regulatory) | `6` | `4` | `16 / 6 / 3` | `42` (`9` / `33`) | `2` | `True` / `True` |
| `R3` | `rbi_msme_amendment_2026_scanned.pdf` | `run-20261208T192250Z` | `988.85` | `False` | `0` / `2` | `2` | `0` | `2` (`0` regulatory) | `2` | `7` | `8 / 2 / 3` | `18` (`4` / `14`) | `0` | `False` / `False` |
| `Prepay161p` | `rbi_prepayment_charges.pdf` (161 pp) | `run-20261208T114820Z` | `2870.11` | `True` | `0` / `0` | `0` | `0` | `0` | `0` | `539` | `987 / 0 / 538` | `186` (`0` / `186`) | `349` | `False` / `False` |

Baseline comparison statuses & rule resolution on `63fe8a3`:
- **`R1+R4`**: `F-001` & `F-002` both `compared / compared / compared` (`circular_vs_policy`, `circular_vs_rule`, `policy_vs_rule` all executed; both matched `RULE-MSE-COLLATERAL-01` via `obligation_semantic_match`). `F-003` was `not_compared_missing_policy / not_compared_missing_rule / not_compared_missing_both` (`unmatched`). `F-004..F-006` were `skipped / skipped / skipped`.
- **`R2`**: All `11` findings had `applicability.value = "FALSE"` (UCB circular inapplicable to SCB KVB) -> all `11` had `skipped / skipped / skipped`. Notably, NIM fallbacks onto `poolside/laguna-xs-2.1` collapsed both `a1/a2` and `a3/a4` to `a1_a2_same_family = True` and `a3_a4_same_family = True`.
- **`R3`**: Both findings disputed (`requires_review=True`) -> `skipped / skipped / skipped`.

---

## 2. Allocation Table as Built (`config/models.toml`) & Operational Deviations

All secrets live exclusively in gitignored `.env` (`TYPHOON_BASE_URL`, `TYPHOON_API_KEY_1..4`, `NVIDIA_API_KEY`), with empty variable names documented in `.env.example` and typed in `src/contracts/settings.py`. Key aliases (`typhoon-1`..`typhoon-4`, `nim`) are used in logs, telemetry, audit events, and run artifacts; API keys never enter cache hashes (`{slot}|{provider}|{model}|{schema}|{system}|{user}`). Temperature is `0.0` everywhere.

| Slot | Paired With | `max_tokens` | `timeout_s` | Primary | Fallback #1 | Fallback #2 | Fallback #3 | NIM Last Fallback |
|---|---|---|---|---|---|---|---|---|
| `a1` | `a2` | `8192` | `30.0` (Typhoon) / `65.0` (NIM) | `typhoon-1` | `typhoon-3` | `typhoon-4` | `typhoon-2` | `nim` (`minimaxai/minimax-m3.1-flash`) |
| `a2` | `a1` | `8192` | `30.0` / `65.0` | `typhoon-2` | `typhoon-4` | `typhoon-3` | `typhoon-1` | `nim` (`nvidia/nemotron-3.5-super-vl-120b-a12b`) |
| `a3` | `a4` | `8192` | `30.0` / `65.0` | `typhoon-3` | `typhoon-1` | `typhoon-2` | `typhoon-4` | `nim` (`minimaxai/minimax-m3.1-flash`) |
| `a4` | `a3` | `8192` | `30.0` / `65.0` | `typhoon-4` | `typhoon-2` | `typhoon-1` | `typhoon-3` | `nim` (`poolside/laguna-xs-2.1`) |
| `a5` | `—` | `2048` | `30.0` / `65.0` | `typhoon-1` | `typhoon-2` | `typhoon-3` | `typhoon-4` | `nim` (`nvidia/nemotron-3-ultra-550b-a55b`) |
| `mid` | `—` | `8192` | `30.0` / `65.0` | `typhoon-2` | `typhoon-1` | `typhoon-4` | `typhoon-3` | `nim` (`minimaxai/minimax-m3.1-flash`) |

Key layout & guard invariants verified in `tests/test_agents/test_provider_chain.py`:
- Concurrent Layer 3 pairs (`a1`/`a2`) and debate pairs (`a3`/`a4`) never share a primary key alias or first-fallback key alias.
- `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` is completely excluded and blocked at `load_model_configs()` time if placed on `a2` or `a4`.
- Independent `AccountRateLimiter(rpm=35, burst=5)` instances per key alias (`get_key_limiter`) avoid pooling four accounts behind one 35 RPM throttle.
- Chain advances **only** on `429`, timeout, connection error, `5xx`, auth/permission failure (`401`/`403`/missing env key), empty content `ValueError`, or stub `RuntimeError`; halts immediately without chain walk on HTTP `400` / non-auth `4xx` or `ValidationError` (and schema repair calls strictly target the already-resolved entry).

### Deviations / Bring-Up Adaptations (No `.md` Prompt Edits)
1. **HTTP streaming for live OpenAI transports (`src/agents/client.py`):** During `R1+R4` bring-up, non-streaming extraction of KVB policy candidate clauses (`3-government-sponsored-programs::i`, 4,059 chars) buffered `>2,049` tokens at `~20–29 tok/s` (`TTFT = 10.12 s`, completion time `107.66 s`), tripping `[providers.typhoon].timeout_s = 30.0` across 3 tenacity retries × 4 keys (`~372 s`) before falling back. Enabling `stream=True` + `stream_options={"include_usage": True}` exclusively when `type(transport) is OpenAI` preserves `timeout_s = 30.0` on true connect/TTFT stalls while allowing valid multi-obligation JSON generations up to `111.76 s` without false `ReadTimeout` retries. Note that OpenTyphoon streaming returns `usage: []` in chunks (token counts record as `0` when omitted by server).
2. **`extract_policy_forms(..., batch_size=4)` (`src/knowledge/loader.py:92`):** Reduced default policy extraction batch size from `8` to `4` to align with `DEFAULT_CLAUSE_BATCH_SIZE = 4` (`src/orchestrator/machine.py`) and avoid large KVB batches exceeding generation windows.
3. **`a5` `max_tokens = 2048`:** Preserved from `integration/fix-round-1` so adjudicator outputs stay bounded.

---

## 3. Per-Key Telemetry Across Live Typhoon Runs (`cache_hits = 0`)

### 3.1 Aggregate Across the 4-Document Pipeline Set (`R1+R4`, `R2`, `R3`, `R5`)

Across `storage/runs/provider_r1_r4.json`, `provider_r2_ucb.json`, `provider_r3_scanned.json`, and `provider_r5_msme_md.json` (`70` HTTP attempts across `68` logical `llm_records` + `2` schema-repair retries):

| Key Alias | Attempt Calls | Live Calls | Cache Hits | HTTP 429s | Fallbacks | Fallback Reasons | Median Latency (`ms`) | Max Latency (`ms`) |
|---|---|---|---|---|---|---|---|---|
| `typhoon-1` | `34` | `34` | `0` | `0` | `0` | `[]` | `5595.39` | `111759.36` |
| `typhoon-2` | `6` | `6` | `0` | `0` | `0` | `[]` | `10057.15` | `20513.15` |
| `typhoon-3` | `15` | `15` | `0` | `0` | `0` | `[]` | `2454.48` | `5949.50` |
| `typhoon-4` | `15` | `15` | `0` | `0` | `0` | `[]` | `2134.72` | `7491.48` |
| `nim` | `0` | `0` | `0` | `0` | `0` | `[]` | `—` | `—` |

### 3.2 Per-Run Key Breakdown (Including `rbi_pdf_v2`)

- **`R1+R4` (`run-20261208T201321Z`):** `typhoon-1`: `14` calls (`med 5829.14 ms`, `max 111759.36 ms`); `typhoon-2`: `2` calls (`med 17058.50 ms`, `max 20513.15 ms`); `typhoon-3`: `6` calls (`med 2838.84 ms`, `max 5949.50 ms`); `typhoon-4`: `6` calls (`med 2752.06 ms`, `max 7491.48 ms`). All `0` 429s, `0` fallbacks.
- **`R2` (`run-20261208T202017Z`):** `typhoon-1`: `13` calls (`med 4735.66 ms`, `max 20371.70 ms`); `typhoon-2`: `4` calls (`med 6133.88 ms`, `max 13136.50 ms`); `typhoon-3`: `9` calls (`med 2454.48 ms`, `max 4563.90 ms`); `typhoon-4`: `9` calls (`med 2045.51 ms`, `max 2704.09 ms`). All `0` 429s, `0` fallbacks.
- **`R3` (`run-20261208T202304Z`):** `typhoon-1`: `1` logical / schema-retry halted call (`med 5116.70 ms`, `max 5116.70 ms`). `0` 429s, `0` fallbacks.
- **`R5` (`run-20261208T202946Z`):** `typhoon-1`: `6` attempts across `5` batches before halt (`med 17949.24 ms`, `max 40101.81 ms`). `0` 429s, `0` fallbacks.
- **`rbi_pdf_v2` (`heldout-pdf-v2-20261208T203900Z`, `use_cache=False`):** `typhoon-1`: `4` calls (`med 30142.59 ms`, `max 46595.27 ms`); `typhoon-2`: `3` calls (`med 14604.49 ms`, `max 25450.78 ms`). All `0` 429s, `0` fallbacks.

---

## 4. Model Family Checks Over `all_resolved` & `FamilyGuard`

In every run on `integration/provider-chain`:
- `all_resolved` across all 6 slots (`a1`, `a2`, `a3`, `a4`, `a5`, `mid`): `["typhoon-v2.5-30b-a3b-instruct"]`.
- `a1_a2_same_family = true` (computed over `all_resolved`, not just last resolved model).
- `a3_a4_same_family = true` (computed over `all_resolved`).
- `family_guard_blocked_count = 0` in live runs because no slot fell back from Typhoon onto a NIM fallback that collided with its pair. `FamilyGuard` remains active on every `LLMClient` instance (`scripts/run_pipeline.py`, `scripts/track_b_e2e.py`, `scripts/run_held_out_pdf_v2.py`) and is verified in `tests/test_agents/test_provider_chain.py::test_family_guard_blocks_paired_fallback_collision` (allowing intentional key rotation within shared Typhoon primary while blocking paired fallback collisions onto the same NIM model family).

---

## 5. Reduction of `C3_RETRY_CEILING` (`2 -> 0`)

- Updated `C3_RETRY_CEILING = 0` in `src/orchestrator/machine.py` (with configurable `retry_ceiling: int = C3_RETRY_CEILING` on `PipelineMachine.__init__`).
- Observed Layer 3 extraction/verification (`a1` / `a2`) call counts:
  - **`R2` (`16` clauses = `4` batches):** dropped from **`a1=12, a2=12` (`24` Layer 3 calls)** on `63fe8a3` (`C3_RETRY_CEILING=2`) to **`a1=4, a2=4` (`8` Layer 3 calls)** — an exact **`3.0×`** call reduction.
  - **`R1` (`6` clauses = `2` circular batches):** dropped from **`a1=6 L3 (+3 policy), a2=6` (`12` L3 calls)** to **`a1=2 L3 (+5 policy), a2=2` (`4` L3 calls)** — exact **`3.0×`** Layer 3 reduction.
  - Note: in `rbi_pdf_v2`, `verified_count` rose (`1 -> 4`, `obligation_agreement_rate = 0.2667`) even with `0` retries because both prompts run on `typhoon-v2.5-30b-a3b-instruct`; on `R1+R4` and `R2`, pass-1 prompt separation disagreed on all clauses (`0` verified), raising `debates` (`3 -> 6` on `R1+R4`, `6 -> 9` on `R2`).

---

## 6. Before-and-After Comparison (`P96`: `63fe8a3` vs `integration/provider-chain`)

| Document / Run | Metric | `63fe8a3` (NIM Baseline) | `integration/provider-chain` (OpenTyphoon) | Delta & Explanation |
|---|---|---|---|---|
| **`R1+R4`** | Orchestrator Wall Clock (`s`) | `893.01` | `120.98` | **`7.38×` faster** inside `orch.run` |
| | Live Calls / 429s / Fallbacks | `18` / `0` / `1` (`a1` -> `minimax`) | `28` attempts / `0` / `0` | Zero fallbacks; zero 429s (0 cache hits on Typhoon) |
| | Verified / Disputed / Findings | `3` / `3` / `6` | `0` / `6` / `6` | Total extracted obligations identical (`6`), but pass-1 A1 vs A2 on Typhoon disputed all `6` (`a1=3, a2=5`) |
| | `regulatory_conflicts` / `l3_disagreements` | `0` / `3` | `0` / `6` | All `6` routed to Layer 4 debate (`6` vs `3`) |
| | Comparisons & Change Intents | `F-001,F-002` `compared` (`6` intents) | All `6` `skipped` (`0` intents) | **Neutrality did not hold on `R1+R4` downstream comparisons**: because all 6 were L3-disputed under `C3_RETRY_CEILING=0`, Layer 5 C5 comparisons did not run |
| **`R2`** | Orchestrator Wall Clock (`s`) | `2402.47` | `129.19` | **`18.6×` faster** inside `orch.run` |
| | Live Calls / 429s / Fallbacks | `33` / `2` / `3` (`a1,a2,a3` -> `poolside` / `minimax`) | `35` / `0` / `0` | Zero 429s, zero fallbacks |
| | Verified / Disputed / Findings | `5` / `6` / `11` | `0` / `9` / `9` | Extracted `9` disputed vs `11` total; all `applicability=FALSE` -> all `skipped`, `0` change intents, `9` debates |
| | Coverage (`total / with_obs / uncovered`) | `16 / 6 / 3` | `16 / 6 / 3` | Coverage flags identical (`3` uncovered clauses) |
| **`R3`** | Orchestrator Wall Clock (`s`) | `988.85` | `28.69` | Halted immediately on `A1` schema error |
| | Live Calls / 429s / Fallbacks | `14` / `0` / `0` | `1` (`typhoon-1`) / `0` / `0` | Did not walk fallback chain on schema failure (`blocked=True`) |
| | Verified / Disputed / Findings | `0` / `2` / `2` | `0` / `0` / `0` | **Provider regression on schema compliance:** Typhoon emitted `obligations.1.action='advise'` twice (outside `require/prohibit/permit/report/disclose`) -> `AgentError` halt + `6` escalations (`1 technical + 5 C3_coverage`) |
| **`R5`** *(integrated verification doc)* | Orchestrator Wall Clock / Coverage | `—` *(not in Step 1 baseline)* | `120.83` (`blocked=True`) | `typhoon-v2.5-30b-a3b-instruct` emitted invalid actions `'identify'` and `'implement'` twice -> `AgentError` halt (`0` findings, `17` escalations = `1 technical + 16 C3_coverage`) |

---

## 7. Work Order §4.3 Carry-Over Fixes

All **3 of 3** carry-over items were fixed and covered in `tests/test_agents/test_provider_chain.py`:
1. **`fallback_reason` preserved across cached replay:** Stored on `Usage` (`src/contracts/envelope.py`) and restored cleanly in `LLMClient.complete()` when `cached=True`, setting `last_fallback_reason` and `last_used_fallback`.
2. **`http_429_count` aggregated per key:** `Usage.attempt_history` records every attempt's `key_alias` and `http_429_retries`, and `summarize_key_telemetry()` emits `http_429_by_key` keyed by alias (attributing retries to the key that actually hit `429` rather than the eventual winning fallback key, without double-counting cached replays).
3. **`conflicts_found` separated from Layer 3 disagreements:** Split on `Finding` (`regulatory_conflicts`, `l3_disagreements`, `gate_blocks` in `src/report/findings.py`), `TrackBRunResult`, `RunStore`, and CLI JSON artifacts (`conflicts_found`, `l3_disagreements_count`, `gate_blocks_count`). On `R1+R4` and `R2`, `conflicts_found == 0` while `l3_disagreements_count` is `6` and `9` respectively.

---

## 8. Least-Confident Result & Why

The result we are **least confident in** is `typhoon-v2.5-30b-a3b-instruct`'s schema stability and `temperature=0.0` determinism on Indian RBI extraction (`R1`, `R3`, `R5`, and KVB Part B `R4`), specifically:
1. **`R3` (`rbi_msme_amendment_2026_scanned.pdf`) & `R5` (`rbi_msme_master_direction_2026.pdf`) halting at `A1` on invalid `action` enums:** OpenTyphoon repeatedly emitted domain verbs outside the strict 5-value Literal (`'advise'` on `R3`; `'identify'`, `'implement'` on `R5`; `'forward'`, `'examine'`, `'refer'`, `'convene'`, `'deal with'` when tested against KVB Part B policy clauses) and failed to self-correct on schema repair retries. Because our client rightly refuses to walk the fallback chain on schema errors and no prompt edits are permitted in this round, whole documents halt at Layer 3.
2. **Cold non-determinism at `temperature=0.0` (`P63`):** On identical cold inputs of `R1` (`p63_cold_run1.json` vs `p63_cold_run2.json`), OpenTyphoon halted on `'advise'` in run 1 (`0` findings) and extracted `6` findings cleanly in run 2 (`6` findings), showing server-side inference non-determinism at `temperature=0.0` that turns `0` findings vs `6` findings on boundary phrases like `"Banks are also advised to..."` into a coin flip.
3. **Downstream consequence on `R1+R4`:** On `R1+R4`, even when `A1` succeeded without `'advise'`, `A1` (`3` obligations) and `A2` (`5` obligations) disagreed on every clause under `C3_RETRY_CEILING=0`, causing all `6` findings to skip Layer 5 (`circular_vs_policy` / `policy_vs_rule` = `skipped`), leaving `RULE-MSE-TAT-01`'s false-positive single-token match (`['sanction']`) on `R2` (`c-credit-facilities-against-deposits::ii`) and `F-002`'s (`9-concessions-to-msmes::d`) gold/silver policy mismatch unresolved without manual review.
