import pytest

from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack
from tests.fixtures import load_pack, load_registry


def test_load_kvb_registry_fixture() -> None:
    reg = load_registry("kvb_msme_policy")
    assert isinstance(reg, ClauseRegistry)
    assert len(reg.clauses) > 50
    assert any(c.has_ocr for c in reg.clauses)
    assert len(reg.find_quote("bank shall not levy any pre-payment charges")) == 1
    assert reg.find_quote("the bank will not charge for prepayment") == []
    for c in reg.clauses:
        assert reg.full_text[c.char_start : c.char_end] == c.text


def test_load_rbi_registry_fixture() -> None:
    reg = load_registry("rbi_prepayment_charges")
    assert isinstance(reg, ClauseRegistry)
    assert reg.document_id == "RBI/DOR/2025-26/170"
    assert len(reg.clauses) > 100
    assert len(reg.find_quote("Pre-payment Charges on Loans")) >= 1
    for c in reg.clauses:
        assert reg.full_text[c.char_start : c.char_end] == c.text


def test_load_rbi_context_pack_fixture_and_isolation() -> None:
    pack = load_pack("CP-rbi-prepayment-0001", track="track_a")
    assert isinstance(pack, ContextPack)
    assert pack.document_id == "RBI/DOR/2025-26/170"
    assert len(pack.target_clauses) >= 1
    assert len(pack.neighbour_clauses) >= 1
    assert pack.document_meta.get("circular_no") == "RBI/DOR/2025-26/170"

    blob = pack.model_dump_json().lower()
    for banned in ("obligation", "a1", "hint", "suggest", "expected", "extracted"):
        assert banned not in blob


def test_missing_fixture_raises_file_not_found() -> None:
    with pytest.raises(FileNotFoundError):
        load_registry("nonexistent_fixture")
    with pytest.raises(FileNotFoundError):
        load_pack("CP-nonexistent-9999")
