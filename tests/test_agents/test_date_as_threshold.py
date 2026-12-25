"""A calendar date a reader puts where a limit belongs is kept as a date, never as a number."""

from datetime import date

import pytest

from src.agents.a1_extractor import validate_extraction_items
from src.contracts.clause import Clause
from tests.fixtures import load_registry

QUOTE = "With effect from April 01, 2027, banks shall give a written statement of all charges."


@pytest.fixture(scope="module")
def clause() -> Clause:
    return load_registry("rbi_prepayment_charges_synthetic").clauses[0]


def read(clause: Clause, value, quote: str = QUOTE, **over):
    raw = {
        "clause_index": 1, "quote": quote, "subject": "every borrower", "action": "disclose",
        "threshold": {"value": value, "unit": "days", "comparator": "=="}, **over,
    }  # fmt: skip
    items, _ = validate_extraction_items([raw], [clause], agent="a1", resolved_model="m")
    return items[0]


def test_a_date_is_not_a_limit(clause: Clause) -> None:
    got = read(clause, 20270401)
    assert got.threshold is None
    assert got.effective_date == date(2027, 4, 1)


def test_the_date_the_reader_did_state_is_kept(clause: Clause) -> None:
    assert read(clause, 20270401, effective_date="2027-05-01").effective_date == date(2027, 5, 1)


@pytest.mark.parametrize(
    ("value", "quote"),
    [
        (90, QUOTE),
        (20271340, QUOTE),  # no such day
        (20270401, "Banks shall report exposures above Rs. 2,02,70,401."),  # stated as such
    ],
)
def test_a_real_limit_is_left_alone(clause: Clause, value: int, quote: str) -> None:
    assert read(clause, value, quote).threshold.value == value
