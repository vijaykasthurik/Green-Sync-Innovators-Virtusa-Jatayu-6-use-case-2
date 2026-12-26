"""Obligations worked on side by side leave the same record as when taken one at a time."""

from __future__ import annotations

import threading
import time

import pytest

from src.audit.c6 import AuditEvent, AuditLog
from src.orchestrator.lanes import run_lanes


class Agent:
    def __init__(self, log: AuditLog) -> None:
        self.audit_log = log
        self.client = None
        self.last_model_used = ""

    def run(self, item: int) -> None:
        self.last_model_used = f"model-{item}"
        time.sleep(0.02 * (4 - item))  # later items finish first
        self.audit_log.append(event(item, "agent"))


def event(item: int, action: str) -> AuditEvent:
    return AuditEvent(
        trace_id="t", span_id=str(item), actor="X", action=action, outcome="ok", payload={}
    )


def work(item, lane) -> None:
    lane.audit.append(event(item, "start"))
    lane.a3.run(item)
    lane.findings.append({"item": item, "model": lane.a3.last_model_used})


def seen(log: AuditLog) -> list[tuple[str, str]]:
    return [(e["span_id"], e["action"]) for e in log.list_events()]


@pytest.mark.parametrize("lanes", [1, 4])
def test_events_and_results_keep_the_order_of_the_items(lanes):
    log = AuditLog(":memory:")
    agent = Agent(log)
    done = run_lanes([0, 1, 2, 3], work, audit_log=log, agents=(agent,) * 4, max_lanes=lanes)
    assert seen(log) == [(str(i), a) for i in range(4) for a in ("start", "agent")]
    assert log.verify_chain()
    # Each lane read its own agent's answer, not the one another lane left behind.
    assert [f for lane in done for f in lane.findings] == [
        {"item": i, "model": f"model-{i}"} for i in range(4)
    ]
    assert agent.last_model_used == ""


def test_the_first_unfinished_item_is_recorded_as_it_happens():
    log = AuditLog(":memory:")
    go_on, started = threading.Event(), threading.Event()

    def first_waits(item, lane) -> None:
        lane.audit.append(event(item, "start"))
        if item == 0:
            started.set()
            assert go_on.wait(5)

    agents = (Agent(log),) * 4
    t = threading.Thread(target=run_lanes, args=([0, 1], first_waits),
                         kwargs={"audit_log": log, "agents": agents})  # fmt: skip
    t.start()
    assert started.wait(5)
    assert seen(log) == [("0", "start")]  # live, while item 0 is still being worked on
    go_on.set()
    t.join(5)
    assert seen(log) == [("0", "start"), ("1", "start")]


def test_a_failure_is_raised_and_what_was_done_stays_on_record():
    log = AuditLog(":memory:")

    def second_fails(item, lane) -> None:
        lane.audit.append(event(item, "start"))
        if item == 1:
            raise RuntimeError("item 1")

    with pytest.raises(RuntimeError, match="item 1"):
        run_lanes([0, 1, 2], second_fails, audit_log=log, agents=(Agent(log),) * 4, max_lanes=1)
    assert seen(log) == [("0", "start"), ("1", "start")]  # item 2 was never started
    assert log.verify_chain()
