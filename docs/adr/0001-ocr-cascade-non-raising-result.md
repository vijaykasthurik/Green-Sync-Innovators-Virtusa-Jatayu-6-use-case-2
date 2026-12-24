# ADR 0001: `OcrCascade.run()` returns a non-raising `CascadeResult` (Option A)

- **Status:** Accepted
- **Date:** 2026-12-24
- **Scope:** `src/docintel/ocr/cascade.py`, `tests/test_docintel/test_ocr.py`, `tests/test_docintel/test_seam_and_fixes.py`

## Context

Two older tests in `tests/test_docintel/test_ocr.py` expected `OcrCascade.run()` to raise `OcrEscalation` when OCR failed the quality gate (and to run fallback on confidence-only failures). Five newer tests in `tests/test_docintel/test_seam_and_fixes.py` (`test_b1`, `test_c1`, `test_c2`, `test_c3`, `test_c5`) and production callers in `src/docintel/api.py` rely on `OcrCascade.run()` returning a non-raising `CascadeResult` carrying `gate_result` and `trace`. Both contracts could not hold simultaneously.

## Decision

Adopt **Option A**: keep `OcrCascade.run()` non-raising and returning `CascadeResult` (`gate_passed`, `gate_result`, `trace`). Update the two superseded tests in `tests/test_docintel/test_ocr.py` to assert `gate_passed is False` and inspect `trace.primary_failures` / `trace.fallback_failures` instead of `pytest.raises(OcrEscalation)`.

## Consequences / Why

1. **Matches current `main` with minimal churn:** 2 superseded test edits instead of changing 5 contract tests plus production callers in `src/docintel/api.py`.
2. **Preserves failure detail:** A raised exception collapses every failure mode into one event. `CascadeResult` keeps which gate failed, which engine produced it, and why — honouring our rule that an empty result and a failed result are distinct facts.
