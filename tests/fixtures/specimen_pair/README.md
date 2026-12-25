# The specimen policy and circular

Two two-page PDFs made up for testing. No bank and no regulator issued them, and every page says so.
What each clause is there to test is written at the top of `scripts/make_specimen_pair.py`.

## Make the PDFs again

    python scripts/make_specimen_pair.py

The same script always writes the same bytes.

## Run them through the product

    cd web && npx playwright test -c ../e2e/specimen/playwright.config.ts --project=chromium

`ai_answers/` holds what the AI service said about these two files on 26 December 2026, so the run
needs no key and sends nothing out. They hold no key. If a PDF, a prompt or a model setting changes,
the answers no longer fit and the run fails. To record them again, put the keys in `.env`, run with
`E2E_AI=live`, and copy `storage/e2e-specimen/ai` over `ai_answers`.

The embedding service is a stand-in that counts words (`e2e/specimen/embedding_stand_in.py`). The run
shows that the product works from end to end. It does not measure how well clauses are matched.
