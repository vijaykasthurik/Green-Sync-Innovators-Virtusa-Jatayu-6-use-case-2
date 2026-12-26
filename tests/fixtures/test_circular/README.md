# The test circular

`test_circular.pdf` is a two-page circular made up for testing. No regulator issued it. Its number
does not exist, and the page says it is a specimen.

| Clause | What it is there to test |
| --- | --- |
| 2 Collateral | A duty with an amount. It conflicts with the live rule for collateral. |
| 3 Acknowledgement | A duty with a time limit. No rule covers it. |
| 4 Disclosure | A duty with an effective date. |
| 5 Review | Sounds like a duty but binds the regulator, not the bank. |

## Make the PDF again

    python scripts/make_test_circular.py

The same script always writes the same bytes.

## `ai_answers/`

The answers the AI service gave for this PDF, recorded on 25 December 2026 from one real run. The
end-to-end test replays them, so it needs no key and sends nothing out. They hold no key.

An answer is found by the exact question asked. If the PDF, a prompt, a model setting or the
comparison changes, the recorded answers no longer fit and the test fails. Record them again:

1. Put the keys in `.env`.
2. Empty `tests/fixtures/test_circular/ai_answers/`.
3. Start the API with `API_LLM_CACHE_DIR` set to that folder.
4. Upload `test_circular.pdf` and wait for the analysis to finish.

To ask the real service in the test instead, set `E2E_AI=live`.
