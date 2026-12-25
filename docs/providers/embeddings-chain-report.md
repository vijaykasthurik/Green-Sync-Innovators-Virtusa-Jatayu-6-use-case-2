# Cloud Embeddings Chain Report — Zero Local Ollama

> **Security:** Zero API keys, raw provider hostnames, or full account IDs appear in this report. Keys are shown only as `key#1`–`key#5`.
> **PR status:** Draft — do not merge until reviewed.

## 1. Preflight Table (2026-12-25, `ap-south-1`)

| Provider | Alias | Native Dim | Keys Working | Median Latency | Status |
| --- | --- | ---: | --- | ---: | --- |
| Cloud primary (`ap-south-1` invoke, multilingual EN/HI/TA) | `embed_primary` | `1024` | **3 / 5** (`key#2`, `key#3`, `key#5`; `key#1`/`key#4` `HTTP_403`) | `~656 ms` | **ACTIVE — PRIMARY** |
| Cloud secondary (`ap-south-1` invoke, 8k max tokens) | `embed_secondary` | `1024` | **3 / 5** (`key#2`, `key#3`, `key#5`; `key#1`/`key#4` `HTTP_403`) | `~1,328 ms` | **ACTIVE — FALLBACK** |
| Secondary LLM provider (`v1/embeddings`) | — | — | `0 / 1` | `563 ms` | **`HTTP_404` — no embeddings endpoint** (skipped honestly) |
| Final LLM provider (10 candidates on `/v1/embeddings` + 3 alternate `/v1/retrieval/*` endpoints) | — | — | `0 / 1` | `~469–687 ms` | **All `HTTP_410 Gone` / `404` / `400` deprecated or not found** (skipped honestly; chain kept as 2-tier) |

## 2. Database & Dimension Decision
- **Option (a) selected:** Both active models natively output **`1024` dimensions**, matching our existing Neon Postgres `embeddings vector(1024)` HNSW table with **zero padding and zero truncation**.
- Migration `db/postgres/migrations/003_embeddings_dim.sql` applied separately to both Neon `main` and `test`: added `dim INTEGER NOT NULL DEFAULT 1024`.

## 3. "One Model Per Run" Design (`src/knowledge/embed.py`)
- `CloudEmbedderChain` caches strictly by `(text_hash, model_alias)`.
- Never mixes vectors from different model aliases in one comparison.
- If the active model fails mid-batch, switches to the next model alias in the chain and **re-encodes all texts in the batch** with the new model.
- Auth errors (`HTTP 401/403`) disable the key for the rest of the run and log masked `key#N disabled: HTTP_403`.
- If every provider in the chain fails, raises `EmbeddingUnavailableError` with status `not_compared_embedding_unavailable`.

## 4. Test Results
- **`tests/test_knowledge/test_embed_cloud_chain.py`:** **`7 passed in 2.04s`**
  - chain order & `1024`-dim check
  - mid-batch failover re-encodes **both** texts with `embed_secondary` (no mixed vectors)
  - cache hit keyed by `(text_hash, model_alias)`
  - dimension mismatch fails loudly (never pads/truncates)
  - `HTTP 403` disables `key#2`/`key#3` and logs masked
  - all-fail raises `not_compared_embedding_unavailable`
  - no-leak check masks embedding vendor names at output boundary
- **Zero `11434` check:** `git grep -n "11434" src/ config/ scripts/ .env.example` returned **`0` hits**.
- **Full 639-test pytest suite on this branch:** Not re-run in this pass (baseline on parent `feat/bedrock-provider-chain` @ `88d6622` was `632 passed, 6 known both failures, 2 skipped without Ollama`).

## 5. Real Run Results (With Bank Policy PDF, Zero Ollama)
- **Circular:** `test-data/synthetic_rbi_msme_amendment_3p.pdf` (SHA-256 `8a7eef59…`)
- **Policy:** `tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf`
- **Trace ID:** `run-20261225T122810Z`
- **Wall clock:** `3m 58s` total (`elapsed_ms: 82,564 ms` pipeline)
- **Findings:** `14` · **Escalations:** `6` · **Audit events:** `329` · **`audit_verified = True`**
- **Independence:** `a1_a2_same_family = False`, `a3_a4_same_family = False`
- **Comparison statuses (LIVE via cloud embeddings, zero Ollama):**
  - `circular_vs_policy_status`: **`compared: 6`**, `skipped: 6`, `not_compared_missing_policy: 2`
  - `circular_vs_rule_status`: **`compared: 2`**, `not_compared_missing_rule: 6`, `skipped: 6`
  - `policy_vs_rule_status`: **`compared: 2`**, `not_compared_missing_rule: 4`, `skipped: 6`, `not_compared_missing_both: 2`

## 6. Data Privacy Disclosure (Important for Mentors)
- Previously, embeddings stayed local on the machine (`Ollama` / `BAAI/bge-m3`).
- With this change, **bank policy clause text is sent to the configured cloud embedding provider (`ap-south-1` regional endpoint)** so that deployments require zero local GPU/Ollama daemon.
- Scanned OCR pages still stay local (`liteparse`); only text clauses are sent for embedding generation. Mentors should be informed of this trade-off honestly if asked.
