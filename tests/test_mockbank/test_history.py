from __future__ import annotations

import json
import re
from itertools import islice

import pytest

from src.contracts.rule import RuleVersion
from src.mockbank import history as h


@pytest.fixture(scope="module")
def committed():
    return h.load_history()


def test_same_seed_gives_byte_identical_output():
    first, second = (h.compress(h.serialise(h.generate_rows(applications=300))) for _ in range(2))
    assert first == second
    other = h.compress(h.serialise(h.generate_rows(seed=1, applications=300)))
    assert other != first


def test_committed_history_is_what_the_generator_produces():
    rows = list(h.generate_rows())
    raw = h.serialise(rows)
    assert h.compress(raw) == h.HISTORY_PATH.read_bytes()
    assert h.render_manifest(h.summarise(rows, raw)) == h.MANIFEST_PATH.read_text(encoding="utf-8")


def test_committed_history_has_the_required_shape(committed):
    assert len(committed) == 45_000
    assert len({r["customer_id"] for r in committed}) >= 2_000
    assert min(r["decided_at"] for r in committed)[:7] == "2025-07"
    assert max(r["decided_at"] for r in committed)[:7] == "2026-06"
    assert not [r for r in committed if r["decision"] == "indeterminate"]


def test_a_rule_changes_version_inside_the_window(committed):
    for rule_id in ("RULE-MSE-TAT-01", "RULE-MSE-PREPAY-01"):
        old, new = (p for p in h.rule_timeline()[rule_id])
        changed = new.live_from.strftime("%Y-%m-%d")
        mine = [r for r in committed if r["rule_id"] == rule_id]
        assert {r["rule_version"] for r in mine if r["decided_at"] < changed} == {old.rule.version}
        assert {r["rule_version"] for r in mine if r["decided_at"] >= changed} == {new.rule.version}


def test_a_real_share_sits_near_the_threshold(committed):
    mine = [r for r in committed if r["rule_id"] == "RULE-MSE-COLLATERAL-01"]
    near = sum(400_000 <= r["facility_amount"] <= 600_000 for r in mine)
    assert near / len(mine) > 0.2
    assert any(r["facility_amount"] == 500_000 for r in mine)


def test_rows_carry_every_field_any_rule_reads(committed):
    rules = json.loads(h.RULES_PATH.read_text(encoding="utf-8"))["rules"]
    for raw in rules:
        condition = RuleVersion(**raw, created_at="t", created_by="t").dsl.split(" THEN ")[0]
        fields = re.findall(r"([a-z_]+)\s*(?:<=|>=|==|!=|<|>)", condition)
        assert fields
        for row in islice(committed, 10):
            assert all(row.get(f) is not None for f in fields)


def test_unreadable_history_is_not_an_empty_history(tmp_path):
    with pytest.raises(h.HistoryUnavailable):
        h.load_history(tmp_path / "missing.gz")
    bad = tmp_path / "bad.gz"
    bad.write_bytes(b"not gzip")
    with pytest.raises(h.HistoryUnavailable):
        h.load_history(bad)
