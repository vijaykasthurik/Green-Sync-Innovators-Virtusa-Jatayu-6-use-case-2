# Preflight Matrix Report (`ap-south-1`)

> **Security:** Zero keys, raw model IDs, provider names, or full account IDs appear in this report. Keys are listed as `key#1`–`key#5` and slots as neutral aliases (`slot_a1`–`slot_a5`, `slot_mid`).
> **Scope:** Preflight only. No runtime code, prompts, agents, or `src/agents/client.py` were changed.

## 1. Why the Previous Run Hung
- `scripts/preflight/bedrock_matrix.py:32` passed a single float `timeout=30.0` with no hard per-cell thread deadline and no `flush=True` on `print()`, so stdout stayed buffered while **`slot_a2`** hung indefinitely inside the streaming socket read (`httpx2`).
- With the fix (hard 18s per-cell thread deadline, `connect=10s`, `read=15s`, `max_retries=0`, at most 1 retry on timeout/throttle, 300s overall limit, 1s pause between cells, flushed live), all 30 cells completed in **223.5s**.

## 2. 5×6 Preflight Matrix (`ap-south-1`)

| Key | `slot_a1` | `slot_a2` | `slot_a3` | `slot_a4` | `slot_a5` | `slot_mid` |
| --- | --- | --- | --- | --- | --- | --- |
| `key#1` | OK (483 ms) | `timeout` | OK (452 ms) | OK (484 ms) | OK (469 ms) | OK (390 ms) |
| `key#2` | OK (452 ms) | `timeout` | OK (375 ms) | OK (467 ms) | OK (484 ms) | OK (422 ms) |
| `key#3` | OK (420 ms) | `timeout` | OK (468 ms) | OK (407 ms) | OK (452 ms) | OK (422 ms) |
| `key#4` | OK (391 ms) | `timeout` | OK (359 ms) | OK (375 ms) | OK (484 ms) | OK (531 ms) |
| `key#5` | OK (375 ms) | `timeout` | OK (469 ms) | OK (452 ms) | OK (297 ms) | OK (420 ms) |

- **Total OK:** **25 / 30** cells
- **Stopped early:** `False` (`elapsed=223.5s`)

## 3. Per-Alias Summary

| Alias | Keys Working | Median Latency |
| --- | ---: | ---: |
| `slot_a1` | 5 / 5 | 420 ms |
| `slot_a2` | **0 / 5** | — (all timed out) |
| `slot_a3` | 5 / 5 | 452 ms |
| `slot_a4` | 5 / 5 | 452 ms |
| `slot_a5` | 5 / 5 | 469 ms |
| `slot_mid` | 5 / 5 | 422 ms |

## 4. Per-Key Summary

| Key | Account (last 4) | Working Aliases |
| --- | --- | --- |
| `key#1` | `…5465` | `slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid` (5/6) |
| `key#2` | `…5027` | `slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid` (5/6) |
| `key#3` | `…9583` | `slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid` (5/6) |
| `key#4` | `…1549` | `slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid` (5/6) |
| `key#5` | `…2662` | `slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid` (5/6) |

- **Distinct accounts:** **5** separate accounts (each key belongs to a different account ID, last 4 digits above).
- *Note:* `sts get-caller-identity` requires SigV4 credentials rather than bearer API keys; last-4 digits were decoded locally from the bearer token's account metadata field without printing any secret.

## 5. Total Calls & Estimated Cost
- **Total calls made:** **35** (25 succeeded on first attempt; 5 `slot_a2` cells retried once each and timed out).
- **Estimated cost:** **< \$0.01 total** (tiny ~10-token prompt, `max_tokens=5`, 25 completed responses).

## 6. Next Actions
1. **Console / route check for `slot_a2`:** All 5 accounts timed out on `slot_a2` in `ap-south-1` (4 hit the 18s hard thread timeout; `key#4` hit the 15s read timeout at `15,327 ms`). Verify in the console whether `slot_a2` is healthy / enabled with streaming enabled in `ap-south-1`, test non-streaming vs streaming, or select a different cross-family model for `slot_a2` before starting Phase 1.
2. **All other 5 aliases (`slot_a1`, `slot_a3`, `slot_a4`, `slot_a5`, `slot_mid`)** are ready on all 5 keys with ~420–469 ms median latency and exact `client.py` kwargs (`temperature=0`, `stream=True`, `stream_options={"include_usage": True}`).
3. **Wait for user approval** before starting Phase 1.
