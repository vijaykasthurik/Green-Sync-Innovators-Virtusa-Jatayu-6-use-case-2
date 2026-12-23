# Policy Corpus Manifest

Generated from the actual PDF files in this repository (SHA-256 and page count verified via `pymupdf`).
Machine-readable copy: [`data/corpus/manifest.json`](../../data/corpus/manifest.json).

| Document ID | Path | Pages | SHA-256 | Ingested | Subject Areas |
|---|---|---:|---|---|---|
| `KVB-MSME-POLICY-2026` | `tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf` | 25 | `f10c4a56c161d7839c03105e511959e22ac4467b95c54416afb2097155278d99` | 2026-12-23 | msme, mse, collateral, collateral-free, credit facilities |
| `RBI-MSME-MASTER-DIRECTION-2026` | `tests/fixtures/track_a/pdfs/rbi_msme_master_direction_2026.pdf` | 15 | `ccc5c07c7e80c8a0ea5657bfd57f2ea5bb9634189cd14db2732b2ea204999d25` | 2026-12-23 | msme, mse, priority sector, collateral |
| `RBI-MSME-AMENDMENT-2026` | `tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf` | 2 | `8bc69adf4c719a47ea90a061a88bf1a39f9d4926c5e093ba169cc0020d7eaf6d` | 2026-12-23 | msme, mse, collateral, collateral-free |
| `RBI-PREPAYMENT-CHARGES-2026` | `tests/fixtures/track_a/pdfs/rbi_prepayment_charges.pdf` | 161 | `7352c4e12185215788d22cbd53390ca86a13527fa74d5349590d8437aa4f01cb` | 2026-12-23 | prepayment, prepayment charges, key facts statement, floating rate |
| `RBI-UCB-CREDIT-FACILITIES-2026` | `tests/fixtures/track_a/pdfs/rbi_ucb_credit_facilities_2026.pdf` | 3 | `1acf465a2628378042d2a62acb44bbbb992473f5c2603d1b54389059365c0160` | 2026-12-23 | ucb, unsecured advances, credit facilities |

## Purpose

`src/knowledge/confirm.py::negative_confirmation(obligation, corpus)` uses this manifest to separate:
- **`absent_confirmed`** — the subject area is covered by at least one document in this manifest and the obligation is genuinely not in it.
- **`absent_unconfirmed`** — the obligation was not found, and no document in this manifest covers its subject area.
- **`not_searched`** — the search could not run (no policy corpus, no index, or no embedder).
