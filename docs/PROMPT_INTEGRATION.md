# PROMPT — Integration

**Virtusa Jatayu S6 · Use case 2 · Green Sync Innovators**
**Repo:** https://github.com/vijaykasthurik/Green-Sync-Innovators-Virtusa-Jatayu-6-use-case-2

**Who runs this:** Maadu drives it. Susai is on call throughout — several steps fail in
Track A's code and Susai fixes them.
**When:** as soon as both halves exist in any form. Not once, at the end. Run it again
after every meaningful change on either side.
**Covers:** milestones **M3** (real grounding) and **M4** (joint run) from
`INTERFACE_CONTRACT.md`.

---

## 1. What integration actually means here

Susai's half turns a PDF into a `ClauseRegistry`. Maadu's half turns a `ClauseRegistry`
into findings. Integration is making the second eat the first's real output instead of a
stand-in — and then fixing everything that reveals.

```
PDF  ──► process_document()  ──►  ClauseRegistry  ──►  A1 ──► C1 ──► …  ──►  ChangeIntent
        └─ Susai ──────────────────────────────┘     └─ Maadu ──────────────────────────┘
                                   ▲
                       the ONLY place the two halves touch
```

Because the seam is one data structure and two functions, integration is mostly about
**the data**, not the code. Expect the failures below to be about whitespace, offsets and
ids — not about imports.

## 2. The rule that keeps this sane

> **When the two halves disagree, `INTERFACE_CONTRACT.md` is right and the code is wrong.**

Not "whoever shouts louder". Not "patch it on the consuming side". If the contract says a
bbox is top-left origin and Track A emits bottom-left, Track A is the bug — even if it is
easier for Maadu to flip it in the dashboard.

And if the contract itself turns out to be wrong, **change the contract in a PR you both
approve**, then both sides update. Never a quiet local workaround. A workaround on one
side is a bug the other side will hit later with no idea why.

---

## 3. Before you start

```bash
git checkout main && git pull
source .venv/bin/activate
pytest -q                 # both tracks' own tests must already be green
```

If either track's own tests are failing, stop. Integration debugging on top of a broken
unit test wastes hours chasing the wrong thing.

Create the branch:

```bash
git checkout -b integration/m3-real-grounding
```

---

## 4. The integration harness

One script that runs the whole pipeline on one PDF and prints what happened at every
seam. This is the tool you will run fifty times; build it properly once.

```python
# scripts/integrate.py
"""End-to-end run with a report at every seam. Usage:
       python -m scripts.integrate tests/fixtures/pdfs/kvb_msme_policy.pdf
"""
from src.contracts.enums import DocType
from src.docintel.api import process_document, build_context_pack   # Track A
from src.agents.a1_extractor import A1Extractor                     # Track B
from src.agents.a2_verifier import A2BlindVerifier
from src.checks.c1_grounding import ground
from src.checks.c3_comparator import compare


def run(pdf_path: str) -> None:
    record, registry = process_document(pdf_path, DocType.CIRCULAR)
    print(f"[A] {record.document_id}")
    print(f"[A] pages={record.page_count} ocr_pages={record.ocr_page_count} "
          f"scanned={record.is_scanned_doc}")
    print(f"[A] clauses={len(registry.clauses)} full_text={len(registry.full_text)} chars")
    ocr_clauses = [c for c in registry.clauses if c.has_ocr]
    print(f"[A] clauses touching OCR: {len(ocr_clauses)}")

    obligations = A1Extractor().run(registry.clauses)
    print(f"[B] A1 produced {len(obligations)} obligations")

    grounded, rejected = [], []
    for ob in obligations:
        r = ground(ob.quote, registry)
        (grounded if r.grounded else rejected).append((ob, r))

    print(f"[SEAM] grounded {len(grounded)} / rejected {len(rejected)}")
    for ob, r in rejected:
        print(f"  REJECTED  {r.reason}\n            quote: {ob.quote[:90]!r}")

    ids = [c.clause_id for c in registry.clauses]
    pack = build_context_pack(registry, ids)
    verified_raw = A2BlindVerifier().run(pack)
    verified = [ob for ob in verified_raw if ground(ob.quote, registry, agent="a2").grounded]
    result = compare([ob for ob, _ in grounded], verified)
    print(f"[B] A2 produced {len(verified_raw)} (grounded {len(verified)}) · "
          f"agree={result.agree} conflicts={len(result.field_conflicts)}")


if __name__ == "__main__":
    import sys
    run(sys.argv[1])
```

Run it:

```bash
python -m scripts.integrate tests/fixtures/pdfs/kvb_msme_policy.pdf
```

It will fail. That is the point — §5 is the list of ways, in the order they usually
appear.

---

## 5. The failures you will hit, and whose they are

Work through these in order. Each has a symptom, the real cause, and who fixes it.

### 5.1 Everything is rejected by C1

**Symptom:** `grounded 0 / rejected 14`. Every quote looks right when you read it.

**Cause, almost always:** whitespace. A1 returns a quote with the spacing it saw; the
registry stores the clause with different spacing because of how fragments were joined.

**Diagnose:**

```python
q = obligations[0].quote
c = registry.get(obligations[0].clause_id)
print(repr(q[:80]))
print(repr(c.text[:80]))
print(repr(" ".join(q.split())[:80]))
print(repr(" ".join(c.text.split())[:80]))     # these last two MUST match
```

**Fix:** if the normalised forms match but `find_quote` still misses, the bug is in
`find_quote` — **Susai**. If the normalised forms differ, look at what differs:

| What differs | Whose bug |
|---|---|
| a space between every character | Susai — fragments joined per glyph, not per span |
| missing spaces between words | Susai — joined with `""` instead of `" "` |
| a trailing `Page 5 of 25` | Susai — running-header strip not applied |
| the model rephrased it | Maadu — A1's prompt is not forcing verbatim copying |
| a `—` where the PDF has `-` | Maadu — the model normalised a character; tighten the prompt |

**Do not "fix" this by loosening `find_quote`.** A loose matcher lets paraphrase through,
and C1 exists precisely to catch paraphrase. Fix the producer.

### 5.2 `clause_id` not found

**Symptom:** `registry.get(ob.clause_id)` returns `None`.

**Cause:** A1 invented or truncated an id. Models are bad at copying long opaque strings.

**Fix — Maadu:** do not ask the model for the id at all. Pass clauses to A1 with a short
index (`[1]`, `[2]`, …), have it return the index, and map back to the real `clause_id` in
your code. Never let a model carry an identifier it did not compute.

### 5.3 Offsets point at the wrong text

**Symptom:** grounding succeeds but the dashboard highlights the wrong lines.

**Cause:** `char_start` / `char_end` are offsets into `full_text`, and `full_text` is
built with the same join as the clause text — or it should be. If the two use different
joins, every offset after the first mismatch is wrong.

**Fix — Susai:** `full_text` and `clause.text` must both come from `join_text()`.
One function, used everywhere.

**Regression test to add, `tests/test_docintel/test_offsets.py`:**

```python
def test_offsets_round_trip(registry):
    for c in registry.clauses:
        assert registry.full_text[c.char_start:c.char_end] == c.text
```

### 5.4 The Context Pack leaks

**Symptom:** A2's answers are suspiciously identical to A1's.

**Cause:** something from A1 reached the pack, or the broker scope is wrong.

**Diagnose — add this assertion and keep it forever:**

```python
# tests/test_orchestrator/test_isolation.py
def test_pack_contains_nothing_from_a1(registry):
    pack = build_context_pack(registry, [registry.clauses[0].clause_id])
    blob = pack.model_dump_json().lower()
    for banned in ("obligation", "a1", "hint", "suggest", "expected", "extracted"):
        assert banned not in blob
```

**Fix:** Susai if `build_context_pack` put it there, Maadu if the broker widened the
scope. Either way this test stays in the suite — it is the only automatic guard that
maker-checker is still real.

### 5.5 A2 and A1 always agree

**Symptom:** `agree=True` on every obligation, including ones a human can see are wrong.

**Cause, in order of likelihood:** both slots are the same model; A2's prompt was copied
from A1's and lightly edited; the pack is leaking (see 5.4).

**Fix — Maadu:** print the resolved model id for each slot at the top of every run. If
`a1.model == a2.model`, the maker-checker is decoration. Different **families**, not
different sizes of the same family.

### 5.6 OCR text grounds but reads wrong

**Symptom:** quotes from page 25 ground fine but the numbers are nonsense.

**Cause:** OCR read it wrong and C1 only proves the quote matches the registry — it cannot
know the registry itself is wrong.

**This is working as designed.** C1 proves provenance, not truth. What catches it is
Susai's C2 double-read and the confidence floor.

**Fix — Maadu:** verify the floor is actually enforced:

```python
def test_ocr_obligation_cannot_autopass(registry_with_ocr):
    ob = make_obligation_from(registry_with_ocr.clauses[0])    # has_ocr is True
    assert requires_human_verification(ob) is True
```

### 5.7 Rate limit, mid-run

**Symptom:** the run dies at obligation 30 with a 429.

**Cause:** the limiter is per-agent instead of account-wide. The Service B free tier caps the
**whole account** at about 40 RPM, so three agents at 20 RPM each is 60 and will fail.

**Fix — Maadu:** one shared token bucket at ~35 RPM across every slot. Then re-run; the
LLM cache means the second run costs almost nothing.

### 5.8 It works for Maadu and not for Susai

**Cause:** environment. Different Python, a missing optional group, a stale `.env`.

**Fix — both:**

```bash
python --version                    # must be 3.11.x on both machines
pip install -e ".[dev]" --upgrade
diff <(sort .env.example) <(sed 's/=.*/=/' .env | sort)   # same keys, values differ
```

---

## 6. Milestone M3 — real grounding

Done when all of these pass:

- ☐ `python -m scripts.integrate tests/fixtures/pdfs/kvb_msme_policy.pdf` runs to the end
- ☐ Track A reports **25 pages, 1 OCR page, `is_scanned_doc` False**
- ☐ A1 produces at least one obligation
- ☐ **at least one quote grounds against the real registry** — not the stand-in
- ☐ a deliberately paraphrased quote is still rejected
- ☐ the offset round-trip test passes for every clause
- ☐ the Context Pack isolation test passes
- ☐ the resolved model ids for A1 and A2 are printed and are **different families**

```bash
pytest -q
git add scripts/integrate.py tests/test_docintel/test_offsets.py tests/test_orchestrator/test_isolation.py
git commit -m "test(integration): M3 real grounding against the live registry"
gh pr create --fill
```

Both approve. Merge.

---

## 7. Milestone M4 — joint run

Extend `scripts/integrate.py` to the end of Phase 1: C4 applicability, C5 diff, A6, and a
`ChangeIntent`.

```python
    from src.knowledge.loader import load_policy
    from src.knowledge.index import HybridIndex
    from src.checks.c4_applicability import evaluate
    from src.checks.c5_diff import diff
    from src.agents.a6_gap_analyst import A6GapAnalyst

    # the bank side goes through Track A's pipeline too — same reader, same provenance
    pol_record, pol_registry = load_policy("tests/fixtures/pdfs/kvb_msme_policy.pdf")
    index = HybridIndex(); index.add(pol_registry, DocType.POLICY)

    for ob, _ in grounded:
        app = evaluate(build_predicate(ob), profile)
        print(f"[B] {ob.clause_id} applicability={app.value} {app.reason}")
        if app.value != "TRUE":
            continue
        hits = index.search(ob.subject, k=5)
        report = diff(ob, hits)
        intents = A6GapAnalyst().run(report)
        for ci in intents:
            print(f"[OUT] {ci.gap_type} risk={ci.risk_score} :: {ci.required_state[:70]}")
```

Note what this does: the **bank's own policy goes through Susai's `process_document()`**
as well. One reader, one provenance model, for circulars and policies alike. If you find
yourself writing a second PDF reader for the policy side, stop — that is the bug.

Done when:

- ☐ one command takes a PDF in and prints at least one `ChangeIntent`
- ☐ every `ChangeIntent` carries its evidence chain: obligation id, policy clause id, rule version
- ☐ a drift finding (`policy_vs_rule`) appears as its own category, not mixed in
- ☐ the dashboard loads the same run and **clicking a finding highlights the quote in the PDF**
- ☐ the C6 audit chain verifies after a full run (`verify_chain()` is True)
- ☐ **the whole run works with the network unplugged**, from the warm cache — test this
  literally, by disconnecting

```bash
git checkout -b integration/m4-joint-run
# ... work ...
git commit -m "feat(integration): M4 full Phase 1 run, PDF to Change Intent"
```

---

## 8. Keeping it integrated

Integration is not a phase you finish. After M4:

- Run `scripts/integrate.py` **before every PR** on either side. It is the real test.
- Add it to CI with the cached fixtures, so a contract break fails the PR, not the demo.
- Any new contract field: PR to `INTERFACE_CONTRACT.md` first, both approve, then both
  sides implement. Never field-first-and-tell-them-later.

**The three tests that must never be deleted,** whatever pressure you are under:

| Test | What it protects |
|---|---|
| offset round-trip | the dashboard highlighting the right lines |
| Context Pack isolation | maker-checker being real rather than theatre |
| paraphrase rejection | C1 catching a model that invents a quote |

Each of them protects a claim you will make to the judges. A green suite with those three
removed is a suite that proves nothing.

---

## 9. Demo run-through

Once M4 holds, rehearse the full path end to end, twice, with the laptop you will present
on:

- ☐ warm the cache: run the demo document all the way through, ahead of time
- ☐ unplug the network and run it again — it must behave identically
- ☐ the PDF highlight is the first thing you show, not the last
- ☐ know your numbers: 25 pages, 1 needing OCR, 60 rows recovered from the page-25 table
- ☐ have the honest answer ready for phases 4–6: designed, specified in
  `Architecture_v4.pdf`, not implemented. Say it before you are asked.

A rehearsed demo that admits its limits beats a polished one that gets caught.
