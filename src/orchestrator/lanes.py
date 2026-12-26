"""Work on independent obligations side by side, with the record written in one fixed order.

One obligation's argument (A3), challenge (A4), ruling (A5) and draft (A6) must follow each other.
Two obligations have nothing to wait for from each other. Each gets a lane: its own agents, its own
results, and its own place in the audit log. The first unfinished lane writes straight through, so
a live run still shows progress; the lanes behind it hold their events until their turn. The log
therefore reads exactly as if the obligations had been taken one at a time.
"""

import copy
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from src.audit.c6 import AuditEvent, AuditLog

# The same bound the reading of clauses uses. Each lane has one model call open at a time.
MAX_LANES = 4


class _OrderedAudit:
    """Lets several lanes write to one hash-chained log without their events mixing."""

    def __init__(self, log: AuditLog, lanes: int) -> None:
        self._log = log
        self._lock = threading.Lock()
        self._held: list[list[AuditEvent]] = [[] for _ in range(lanes)]
        self._done = [False] * lanes
        self._head = 0

    def append(self, lane: int, event: AuditEvent) -> None:
        with self._lock:
            if lane == self._head:
                self._log.append(event)
            else:
                self._held[lane].append(event)

    def close(self, lane: int) -> None:
        with self._lock:
            self._done[lane] = True
            while self._head < len(self._done) and self._done[self._head]:
                self._head += 1
                if self._head < len(self._done):
                    for event in self._held[self._head]:
                        self._log.append(event)
                    self._held[self._head].clear()


class LaneAudit:
    """The part of AuditLog an agent uses, bound to one lane."""

    def __init__(self, ordered: _OrderedAudit, lane: int) -> None:
        self._ordered = ordered
        self._lane = lane

    def append(self, event: AuditEvent) -> None:
        self._ordered.append(self._lane, event)


@dataclass
class Lane:
    """What one obligation works with and what it leaves behind."""

    audit: LaneAudit
    a3: Any
    a4: Any
    a5: Any
    a6: Any
    escalations: list[Any] = field(default_factory=list)
    debates: dict[str, Any] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)


def _own_copy(agent: Any, shared_log: AuditLog, audit: LaneAudit) -> Any:
    """An agent that remembers only its own last call. Keys, limits and cache stay shared."""
    own = copy.copy(agent)
    if getattr(agent, "client", None) is not None:
        own.client = copy.copy(agent.client)
    if getattr(agent, "audit_log", None) is shared_log:
        own.audit_log = audit
    return own


def run_lanes(
    items: Sequence[Any],
    work: Callable[[Any, Lane], None],
    *,
    audit_log: AuditLog,
    agents: tuple[Any, Any, Any, Any],
    max_lanes: int | None = None,
) -> list[Lane]:
    """Run ``work`` for every item and return the lanes in the order of the items.

    If any item fails, the first failure in item order is raised after the work already under way
    has been recorded; items not yet started are left alone.
    """
    if not items:
        return []
    ordered = _OrderedAudit(audit_log, len(items))
    lanes: list[Lane] = []
    for i in range(len(items)):
        audit = LaneAudit(ordered, i)
        lanes.append(Lane(audit, *(_own_copy(a, audit_log, audit) for a in agents)))

    stop = threading.Event()

    def _one(i: int) -> None:
        try:
            if not stop.is_set():
                work(items[i], lanes[i])
        except BaseException:
            stop.set()
            raise
        finally:
            ordered.close(i)

    with ThreadPoolExecutor(max_workers=max(1, min(max_lanes or MAX_LANES, len(items)))) as pool:
        futures = [pool.submit(_one, i) for i in range(len(items))]
    for f in futures:
        f.result()
    return lanes
