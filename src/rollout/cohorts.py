"""Who is inside a rollout stage. Pure: same answer after a restart, on any machine."""

from __future__ import annotations

from hashlib import sha256

# The demonstration ladder. This is the only place it is written down.
DEMO_COHORTS: dict[int, list[str]] = {
    0: [],
    5: ["user-1"],
    25: ["user-1", "user-2"],
    50: ["user-1", "user-2", "user-3"],
    100: ["user-1", "user-2", "user-3", "user-4", "user-5"],
}
STAGES = tuple(sorted(DEMO_COHORTS))
DEMO_USERS = tuple(DEMO_COHORTS[100])


def in_cohort(subject: str, share: int) -> bool:
    """Demo users follow the table; every other customer number is placed by its hash."""
    if subject in DEMO_USERS:
        stage = max((s for s in STAGES if s <= share), default=0)
        return subject in DEMO_COHORTS[stage]
    return int(sha256(subject.encode()).hexdigest(), 16) % 100 < share


def next_stage(share: int) -> int | None:
    return next((s for s in STAGES if s > share), None)
