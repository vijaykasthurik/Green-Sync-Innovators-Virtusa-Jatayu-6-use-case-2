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
- **`tests/test_knowledge/test_embed_cloud_chain.py` + `test_embedders.py` + `test_loader_b6.py` + `test_e2e/test_track_b_round3_fixes.py`:** **`25 passed, 0 failed, 0 skipped` in `1m 54s`**
  - Fixed 3 stale `OllamaLocalEmbedder`/`LocalBGEEmbedder` collection errors (`bdcaeb2`).
  - `test_live_cloud_embed_hybrid_index_persistence_and_retrieval` and `test_g_live_cloud_loader_to_hybrid_index` **both passed live** against cloud embeddings (`0` skips).
  - `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` (previously failing on `main` when Ollama was off) **now passes** using cloud embeddings.
- **Zero `11434` check:** `git grep -n "11434" src/ config/ scripts/ .env.example` returned **`0` hits**.
- **3 branch-only failures from full run `09ab7e4` — all fixed (one commit each):**
  1. `test_audit_alias.py::test_identifiers_are_aliased_and_source_text_is_not` — **(B) real regression:** added legacy `bge-m3` to `_VENDOR_ID` in `src/audit/alias.py` (`10b40d0`); added `test_source_text_with_nova_titan_amazon_aws_is_unchanged_and_c1_grounds` (`2661c8e`).
  2. `test_contracts/test_interface_contract_sync.py::test_interface_contract_doc_matches_src_contracts_models_and_enums` — **(A) expected update:** synced `docs/INTERFACE_CONTRACT.md:284` `ollama_base_url` default to `""` (`95bdb43`).
  3. `test_rules/test_rule_core.py::test_run_pipeline_embedder_matches_models_toml` — **(A) expected update:** updated to assert `CloudEmbedderChain` (`0e1e1ec`).
- **Targeted verification:** `test_audit_alias.py` + `test_interface_contract_sync.py` + `test_rule_core.py` + `test_bedrock_chain.py`: **`37 passed in 3.04s`**.
- **Pending:** Rerun Bedrock embed preflight on `key#1` and `key#4` after user enables model access. Full suite run on `09ab7e4` was `8 failed, 639 passed, 0 skipped` (5 known `both` failures + the 3 above now fixed and passing).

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
