# Merge report: `main` into `feat/flow-clickable`

26 December 2026. `main` at `2ec955e` was merged into the branch. Nothing was pushed to `main`, and no
pull request was opened.

## Read this before opening a pull request

1. **Without Bedrock keys, the merged code cannot analyse a circular on the test computer.** The run
   finishes as "succeeded", with 0 requirements and the note "The check stopped after reading; no
   comparison was made." Every Bedrock step is skipped for lack of a key. The rule that keeps the two
   readers on different model families lets only one of them use Typhoon. The other is left with the
   NVIDIA backup, which timed out on every attempt (40 s and 200 s), so that reader never finishes.
2. **The policy comparison did not run.** It has still never run on this computer. The policy could not
   be indexed (`EmbeddingUnavailableError`), and the plan said "the policy comparison service was not
   running". It needs `BEDROCK_API_KEY_*`.
3. **The recorded AI answers no longer match.** `main` made Bedrock the first model, and the recording
   key includes the model name. All 14 lifecycle recordings are from Typhoon. The lifecycle test over
   HTTP (13 steps), the lifecycle browser test and the specimen browser test fail for this reason.
   With the old `config/models.toml` put back for one run, the lifecycle test over HTTP passed
   (14 passed, 1 skipped). Recording again needs Bedrock keys.

## The five conflicts

| File | Resolution |
| --- | --- |
| `src/api/config.py` | The branch's live rule and policy sources. `main`'s wording about the cloud embedding chain. Nothing reads `tests/fixtures` |
| `tests/test_e2e/test_track_b_round3_fixes.py` | `main`'s side |
| `src/api/reference.py` | Both imports |
| `src/api/app.py` | `main`'s `list_run_summaries`, which filters by status and searches text as the branch did |
| `.env.example` | Every variable from both, grouped, without values. Names with a default in the code are commented out: an empty value such as `LLM_CACHE=` stops the program, and `make docker-up` copies this file |

`OLLAMA_BASE_URL` is no longer in `.env.example`, because `main` removed it.

## Found where the two sides met without a text conflict

- The Postgres run list, new on `main`, lacked the policy name, the rule source and the "compared with
  no system rule" warning that the branch had added. Added. It was not run against Postgres.
- `main`'s `test_reference_cloud_embed_gate.py` replaced a function the branch no longer has. It now
  replaces `_chosen_policy`. Its three tests pass.
- `tests/README.md` still asked for an Ollama server. Updated.
- The specimen browser test still starts a stand-in for Ollama, which nothing calls now. Not changed.

`src/knowledge/embed.py`, `src/knowledge/index.py`, `config/models.toml` and `src/audit/alias.py` are
identical to `main`. No `11434` or `OllamaLocalEmbedder` remains in code; the gate test names the port
only to assert that it is never called.

## Checks

| Check | Result |
| --- | --- |
| ruff (`src`, `tests`, `scripts`, `e2e`) | 1 error left: a long line at `src/knowledge/embed.py:174`, left as the merge left it. `main` alone has 70; the others are fixed in a separate commit |
| Web typecheck, lint, build | Clean, with the earlier warning about one large chunk |
| Web unit tests | 126 passed |
| Python suite | See below |
| Browser suite, merged | 160 tests: 156 passed, 4 skipped, 0 failed |
| Specimen and lifecycle browser tests, merged | Both failed (reason 3 above). Both passed before the merge |

### Browser suite by test

- **Against the branch before the merge:** the same 160 tests. One changed: in Firefox,
  `users-issues-rollout.spec.ts`, "reports a critical issue and blocks advancing rollout to 50%", went
  from failed to passed. That fault was in the test and was fixed on the branch before this merge.
- **Against `main`:** `main` has 108 tests: 102 passed, 4 skipped, 2 failed. All 108 are among the 160.
  Two changed, both from failed to passed: `edge-hover-label.spec.ts`, "Edge hover tooltip sits on top
  layer with no node overlap", at 1920x1080 in Chromium and at 1440x900 in Firefox. The other 52 tests
  exist only on the branch.

### Python failures, by cause

- 13 lifecycle steps: the recorded answers (reason 3).
- 28 tests in `tests/db/test_golden_and_postgres.py`, failing on `main` too: they expect two recorded
  runs under `storage/api`, which git ignores and this computer does not have.
- `test_layer5_policy_topic_guard_prevents_prepayment_mismatch`: needs a Bedrock key. It was skipped
  before, when it needed Ollama.
- `test_stage4_real_pdf_and_fixture_path_and_pack_review_markings`: fails on `main` too. It passed on
  the branch before the merge. Cause not investigated.
- 2 document-reading tests in `tests/test_docintel/`: failed before the merge and on `main`.

## Not run

- Anything with Bedrock: there are no keys on this computer.
- The Postgres tests and the hosted database: no `TEST_POSTGRES_URL`, and `psycopg` is not installed.
- The held-out sets.

## Python suite by test

| Python suite | Tests | Passed | Skipped | Failed |
| --- | --- | --- | --- | --- |
| `feat/flow-clickable` before the merge | 766 | 752 | 12 | 2 |
| `main` (`2ec955e`) | 714 | 637 | 43 | 34 |
| Merged | 848 | 759 | 44 | 45 |

### Changed outcome against the branch before the merge (15)

| Test | Branch before | Merged |
| --- | --- | --- |
| `tests/test_e2e/test_lifecycle_over_http.py::test_02_every_obligation_has_its_quote` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_03_the_circular_is_compared_with_the_live_rule` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_04_an_approver_accepts_the_change_but_never_on_their_own_run` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_05_the_acceptance_opens_a_draft_with_the_circulars_sentence` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_06_the_draft_is_backtested` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_07_three_people_each_sign_their_own_leg` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_08_shadow_starts_and_sees_enough_traffic` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_09_an_admin_moves_the_first_stage` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_10_a_borrower_reports_a_critical_issue` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_11_the_issue_blocks_the_next_stage` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_12_a_viewer_is_refused_every_action` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_13_an_admin_rolls_back` | passed | failed |
| `tests/test_e2e/test_lifecycle_over_http.py::test_14_every_record_of_the_sequence_verifies` | passed | failed |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` | skipped | failed |
| `tests/test_orchestrator/test_stage4_seam.py::test_stage4_real_pdf_and_fixture_path_and_pack_review_markings` | passed | failed |

### Removed by the merge (`main` deleted them with Ollama) (5)

| Test | Branch before | Merged |
| --- | --- | --- |
| `tests/test_knowledge/test_embedders.py::test_live_ollama_bge_m3_hybrid_index_persistence_and_retrieval` | skipped | removed |
| `tests/test_knowledge/test_embedders.py::test_local_bge_embedder_uses_d_drive_cache_and_is_repeatable` | passed | removed |
| `tests/test_knowledge/test_embedders.py::test_ollama_local_embedder_handles_connection_and_model_errors` | passed | removed |
| `tests/test_knowledge/test_embedders.py::test_ollama_local_embedder_targets_loopback_only` | passed | removed |
| `tests/test_knowledge/test_loader_b6.py::test_g_live_ollama_loader_to_hybrid_index_bge_m3` | skipped | removed |

### Changed outcome against `main` (2)

| Test | `main` | Merged |
| --- | --- | --- |
| `tests/test_docintel/test_events_and_inspector.py::test_streamlit_extracted_text_tab_digital_and_scanned_pdfs` | failed | passed |
| `tests/test_orchestrator/test_stage5_review_gates.py::test_stage5_real_track_a_non_groundable_fragment_fails_c1` | failed | passed |

### Failing on the merged code and on `main` alike (32)

| Test | `main` | Merged |
| --- | --- | --- |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__audit]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__changes]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__comparisons]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__events_log]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__pages]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__requirements]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_calls]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_metrics]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_obligations]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_page_1]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_pages]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_reviews]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__summary]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__audit]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__changes]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__comparisons]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__events_log]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__pages]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__requirements]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_calls]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_metrics]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_obligations]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_page_1]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_pages]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_reviews]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__summary]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[runs_list]` | failed | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[studio_trend]` | failed | failed |
| `tests/test_docintel/test_api_and_pack.py::test_fix_h_retains_low_confidence_fragment_marks_clause_review_and_blocks_grounding` | failed | failed |
| `tests/test_docintel/test_ocr.py::test_kvb_page_25_recovers_4x60_table` | failed | failed |
| `tests/test_e2e/test_track_b_round3_fixes.py::test_layer5_policy_topic_guard_prevents_prepayment_mismatch` | failed | failed |
| `tests/test_orchestrator/test_stage4_seam.py::test_stage4_real_pdf_and_fixture_path_and_pack_review_markings` | failed | failed |

### New to the branch, arrived with `main` (87)

| Test | Merged |
| --- | --- |
| `tests/db/test_auth_store_users.py::test_file_auth_store_create_login_duplicate` | passed |
| `tests/db/test_auth_store_users.py::test_pg_auth_store_create_login_duplicate` | skipped |
| `tests/db/test_golden_and_postgres.py::test_concurrent_audit_chain_no_fork` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__audit]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__changes]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__comparisons]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__events_log]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__pages]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__requirements]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_calls]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_metrics]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_obligations]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_page_1]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_pages]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__studio_reviews]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-089b92f6998de204__summary]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__audit]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__changes]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__comparisons]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__events_log]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__pages]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__requirements]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_calls]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_metrics]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_obligations]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_page_1]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_pages]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__studio_reviews]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[r-2a1cb20a9d9ee989__summary]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[runs_list]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_file_backend[studio_trend]` | failed |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__audit]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__changes]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__comparisons]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__events_log]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__pages]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__requirements]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_calls]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_metrics]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_obligations]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_page_1]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_pages]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__studio_reviews]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-089b92f6998de204__summary]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__audit]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__changes]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__comparisons]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__events_log]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__pages]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__requirements]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_calls]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_metrics]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_obligations]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_page_1]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_pages]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__studio_reviews]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[r-2a1cb20a9d9ee989__summary]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[runs_list]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_golden_postgres_backend[studio_trend]` | skipped |
| `tests/db/test_golden_and_postgres.py::test_pg_embedding_cache_and_cosine` | skipped |
| `tests/db/test_worker_and_sse.py::test_sse_streams_failed_run_and_honours_last_event_id` | skipped |
| `tests/db/test_worker_and_sse.py::test_worker_load_job_reads_from_file_store` | passed |
| `tests/db/test_worker_and_sse.py::test_worker_load_job_reads_from_postgres_without_job_json` | skipped |
| `tests/test_agents/test_bedrock_chain.py::test_a_all_slots_eight_entries_and_cross_family` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_b_alias_masks_bedrock_ids_hosts_and_key_names` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_b_output_boundary_masks_ocr_engine_while_internal_preserves_it` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_c_independence_note_and_execution_mode` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_d_call_cap_stops_cleanly` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_e_cache_key_unchanged_and_separate_rate_limiters` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_f_400_does_not_advance` | passed |
| `tests/test_agents/test_bedrock_chain.py::test_f_failover_429_auth_disable_timeout_then_key4` | passed |
| `tests/test_api/test_reference_cloud_embed_gate.py::test_all_providers_down_excludes_policy_with_same_message` | passed |
| `tests/test_api/test_reference_cloud_embed_gate.py::test_cloud_chain_up_includes_policy_and_never_hits_localhost` | passed |
| `tests/test_api/test_reference_cloud_embed_gate.py::test_probe_timeout_treated_as_unknown_and_allows_policy` | passed |
| `tests/test_audit_alias.py::test_source_text_with_nova_titan_amazon_aws_is_unchanged_and_c1_grounds` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_all_fail_returns_unavailable_status` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_auth_403_disables_key_masked` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_cache_keyed_by_model_alias_and_text_hash` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_dimension_mismatch_fails_never_pads` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_models_toml_embed_chain_order_and_dim` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_no_leak_masks_cohere_and_titan` | passed |
| `tests/test_knowledge/test_embed_cloud_chain.py::test_one_model_per_run_reencodes_all_texts_on_mid_batch_switch` | passed |
| `tests/test_knowledge/test_embedders.py::test_cloud_chain_all_fail_raises_unavailable_status` | passed |
| `tests/test_knowledge/test_embedders.py::test_cloud_chain_uses_one_model_and_falls_back_cleanly` | passed |
| `tests/test_knowledge/test_embedders.py::test_deterministic_test_embedder_is_repeatable` | passed |
| `tests/test_knowledge/test_embedders.py::test_live_cloud_embed_hybrid_index_persistence_and_retrieval` | skipped |
| `tests/test_knowledge/test_loader_b6.py::test_g_live_cloud_loader_to_hybrid_index` | skipped |
