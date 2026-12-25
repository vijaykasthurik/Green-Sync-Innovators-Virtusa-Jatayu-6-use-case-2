"""A comparison that was not made says the true reason, never another one."""

import pytest

from src.api import vocab
from src.api.readmodels import not_compared_reason

DISAGREED = {"l3_disagreements": ["Layer 3 A1 vs A2 disagreement exceeded retry ceiling"]}


@pytest.mark.parametrize(
    ("finding", "expected"),
    [
        ({"regulatory_conflicts": ["x"], **DISAGREED, "a5_ruling": "applies"}, "conflict"),
        ({**DISAGREED, "a5_ruling": "cannot_determine"}, "undecided"),
        ({**DISAGREED, "a5_ruling": "does_not_apply"}, "not_a_requirement"),
        ({"applicability": {"value": "FALSE"}}, "not_applicable"),
        ({"gate_blocks": ["Blocked: clause touches failed_pages=[2]"]}, "failed_page"),
    ],
)
def test_a_stopped_check_gives_its_own_reason(finding, expected):
    assert not_compared_reason("skipped", {}, finding) == vocab.STOPPED[expected]


def test_an_unrecorded_reason_is_not_guessed():
    text = not_compared_reason("skipped", {}, {})
    assert text == vocab.NOT_COMPARED["skipped"]
    assert text not in vocab.STOPPED.values()
