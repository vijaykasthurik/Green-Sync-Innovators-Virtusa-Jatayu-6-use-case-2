# Test Suite Environment Guide

## Running the Full Suite

```powershell
.venv\Scripts\python.exe -m pytest tests/ -v --tb=short
```

## Required Local Test Dependencies

1. **Local Local service daemon with `embedding-model-a` (`http://127.0.0.1:11434`):**
   - Full-suite execution requires a running local Local service instance with the `embedding-model-a` embedding model installed (`local-service serve` with `LOCAL_SERVICE_MODELS` pointing to the pulled `embedding-model-a` weights).
   - Without `local-service serve`, `test_layer5_policy_topic_guard_prevents_prepayment_mismatch` (`tests/test_e2e/test_track_b_round3_fixes.py`) raises `RuntimeError: Cannot connect to local Local service at http://localhost:11434`, and the two `@pytest.mark.live_local` tests (`tests/test_knowledge/test_embedders.py`, `tests/test_knowledge/test_loader_b6.py`) skip.
   - *(Note: The earlier `"OCR_ENABLE_PADDLE must stay off"` constraint was retired 14 Dec 2026 — Paddle removed, protobuf unpinned.)*

2. **Optional `ocria-nano` OCR Engine Tests (`@pytest.mark.ocria_weights`):**
   - Requires the optional extra `pip install -e ".[ocria]"` (`liteparse==2.23.4`) and locally pulled `ocria-nano@1.5.0` weights (`lit models pull ocria-nano` or `from_dir=...`).
   - Weight-dependent tests (`P183`–`P187`, `P189`) are explicitly marked `@pytest.mark.ocria_weights`; when weights are absent they must be reported as `not_run_missing_dependency` rather than counted as passes or silent skips.
   - Pure unit tests (`P180`–`P182`) and Apache-2.0 RapidOCR baseline tests (`P188`) require no external model weights.
