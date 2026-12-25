"""The same obligation in another run is the same question, so a kept answer is found again."""

import json

from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.base import ModelConfig
from src.agents.client import Usage
from src.contracts.obligation import Obligation


class _Asked:
    config = ModelConfig(provider="nvidia", model="m", fallback="fb")

    def __init__(self) -> None:
        self.questions: list[str] = []

    def complete(self, system, user, *, schema=None, **_):  # type: ignore[no-untyped-def]
        self.questions.append(user)
        answer = {"ruling": "applies", "reasoning": "r", "confidence": 0.9}
        usage = Usage(model="m", latency_ms=0.0)
        return (schema.model_validate_json(json.dumps(answer)) if schema else "text"), usage


def _obligation(run: str) -> Obligation:
    return Obligation(
        obligation_id=f"{run}::disputed-1", document_id="D", clause_id="D::1",
        quote="Banks shall disclose.", subject="s", action="disclose",
    )  # fmt: skip


def test_the_run_is_not_part_of_the_question() -> None:
    asked = _Asked()
    for run in ("run-20260101T000000Z", "run-20260202T000000Z"):
        ob = _obligation(run)
        A3Advocate(asked).run(ob, {})  # type: ignore[arg-type]
        A4Challenger(asked).run(ob, "for", {})  # type: ignore[arg-type]
        A5Adjudicator(asked).run(ob, "for", "against")  # type: ignore[arg-type]
    assert asked.questions[:3] == asked.questions[3:]
    assert "Banks shall disclose." in asked.questions[0]
