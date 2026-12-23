from __future__ import annotations

import pytest

from src.backtest.harness import run_backtest
from src.backtest.models import Direction
from src.impact import analysis
from tests.lifecycle_helpers import LAKH, history, rule


@pytest.fixture()
def backtest():
    live = rule()
    rows = history(live, [k * LAKH for k in range(1, 51)])
    return run_backtest(rule(2, 25 * LAKH), live, rows, history_manifest="test")


def test_a_small_one_way_change_passes(backtest):
    i = analysis.analyse_impact(backtest)
    assert (i.gate, i.blocked_by) == ("passed", None)
    assert i.affected_customers == i.affected_applications == 5
    assert i.segments["borrower_class"] == {"MSE": 5}


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"changed_pct": 31.4}, "changed_pct 31.4 exceeds 25.0"),
        ({"affected_customers": 10_001}, "affected_customers 10001 exceeds 10000"),
        ({"direction": Direction(stricter=2, looser=3)}, "2 stricter and 3 looser"),
        ({"direction": Direction(unclassified=4)}, "4 changed decisions cannot be called"),
    ],
)
def test_a_block_says_why_in_words(backtest, changes, words):
    i = analysis.analyse_impact(backtest.model_copy(update=changes))
    assert i.gate == "blocked" and words in i.blocked_by


def test_the_limits_themselves_are_allowed(backtest):
    at = backtest.model_copy(update={"changed_pct": 25.0, "affected_customers": 10_000})
    assert analysis.analyse_impact(at).gate == "passed"
