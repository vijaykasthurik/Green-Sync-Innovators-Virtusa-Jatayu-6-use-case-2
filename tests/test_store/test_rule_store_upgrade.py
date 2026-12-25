"""A rule store made before drafts carried their finding keeps its data and its locks."""

from __future__ import annotations

import sqlite3

import pytest

from src.store import rules
from tests.lifecycle_helpers import RULE_ID, rule


def test_an_old_store_is_upgraded_and_stays_append_only(tmp_path):
    db = tmp_path / "rules.sqlite3"
    columns = "  finding_id           TEXT,\n  source_run           TEXT,\n"
    old = rules._SCHEMA_SQL.replace(columns, "")
    old = old.replace(" finding_id,\n                 source_run,", "")
    assert "finding_id" not in old and "source_run" not in old
    con = sqlite3.connect(db)
    con.executescript(old)
    con.execute(
        "INSERT INTO rule_versions (rule_id, version, status, dsl, created_at, created_by) "
        "VALUES (?, 1, 'live', 'IF loan_amount > 1 THEN require_collateral = TRUE', 't', 't')",
        (RULE_ID,),
    )
    con.commit()
    con.close()

    store = rules.RuleStore(db)
    rules.RuleStore(db)  # opening it again changes nothing
    kept = store.get_live(RULE_ID)
    assert kept.version == 1 and kept.finding_id is None and kept.source_run is None
    store.create_draft(rule(2, finding_id="F-001", source_run="r-1"), actor="t")
    assert store.get_version(RULE_ID, 2).finding_id == "F-001"

    con = sqlite3.connect(db)
    for column in ("finding_id", "source_run", "dsl"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            con.execute(f"UPDATE rule_versions SET {column} = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        con.execute("DELETE FROM rule_versions")
    con.close()
