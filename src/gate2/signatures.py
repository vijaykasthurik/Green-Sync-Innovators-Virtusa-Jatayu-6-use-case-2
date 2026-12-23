"""Gate 2: compliance, risk and IT each sign, and no person signs twice.

The database enforces the separation as well as this module: one signature per leg and one
per person for each version, and no signature can be changed or removed.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from src.contracts.rule import RuleStatus, RuleVersion
from src.rollout.ledger import Ledger, event, now_iso
from src.store.rules import NotAuthorised, RuleStore

Leg = Literal["compliance", "risk", "it"]
Destination = Literal["authoring", "extraction", "closed"]
LEGS: tuple[Leg, ...] = get_args(Leg)


class Signature(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    leg: Leg
    decision: Literal["approve", "reject"]
    reason: str
    destination: Destination | None = None
    actor: str
    actor_name: str
    signed_at: str


class Gate2State(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    version: int
    status: Literal["waiting", "passed", "rejected"]
    signatures: list[Signature] = Field(default_factory=list)
    waiting_for: list[Leg] = Field(default_factory=list)
    destination: Destination | None = None

    @property
    def blocked_by(self) -> str | None:
        if self.status == "rejected":
            s = next(s for s in self.signatures if s.decision == "reject")
            return f"Gate 2 was rejected by {s.actor_name} ({s.leg}): {s.reason}"
        if self.waiting_for:
            return f"Gate 2 is waiting for: {', '.join(self.waiting_for)}"
        return None


class SignatureRefused(Exception):
    """The signature conflicts with the state of the gate."""


def gate2_state(ledger: Ledger, rule_id: str, version: int) -> Gate2State:
    signed = [
        Signature(**r)
        for r in ledger.rows(
            "SELECT leg, decision, reason, destination, actor, actor_name, signed_at "
            "FROM gate2_signatures WHERE rule_id = ? AND version = ? ORDER BY id",
            (rule_id, version),
        )
    ]
    rejection = next((s for s in signed if s.decision == "reject"), None)
    waiting = [] if rejection else [x for x in LEGS if x not in {s.leg for s in signed}]
    return Gate2State(
        rule_id=rule_id,
        version=version,
        status="rejected" if rejection else ("waiting" if waiting else "passed"),
        signatures=signed,
        waiting_for=waiting,
        destination=rejection.destination if rejection else None,
    )


def sign(
    store: RuleStore,
    ledger: Ledger,
    rule_id: str,
    version: int,
    *,
    leg: Leg,
    decision: Literal["approve", "reject"],
    actor: str,
    actor_name: str,
    actor_role: str,
    reason: str = "",
    destination: Destination | None = None,
) -> Gate2State:
    rule = store.get_version(rule_id, version)
    if rule is None:
        raise KeyError(f"{rule_id}@{version}")
    reason = reason.strip()
    if decision == "reject" and not (reason and destination):
        raise ValueError("A rejection needs a reason and a destination.")
    if decision == "approve" and destination:
        raise ValueError("Only a rejection has a destination.")

    def check() -> None:
        state = gate2_state(ledger, rule_id, version)
        mine = next((s for s in state.signatures if s.actor == actor), None)
        if mine:
            raise SignatureRefused(
                f"{actor_name} already signed the {mine.leg} leg of version {version}. "
                "One person may sign only one leg."
            )
        if actor_role != leg:
            raise NotAuthorised(f"The {leg} leg must be signed by the {leg} role.")
        if rule.status not in (RuleStatus.DRAFT, RuleStatus.SHADOW):
            raise SignatureRefused(f"Version {version} is {rule.status.value}; nothing to sign.")
        if state.status == "rejected":
            raise SignatureRefused(f"The gate is closed. {state.blocked_by}")
        if any(s.leg == leg for s in state.signatures):
            raise SignatureRefused(f"The {leg} leg is already signed.")

    ledger.write(
        event(
            rule_id,
            version,
            "gate2.signed",
            decision,
            actor,
            leg=leg,
            name=actor_name,
            role=actor_role,
            reason=reason,
            destination=destination,
        ),
        "gate2_signatures",
        {
            "rule_id": rule_id,
            "version": version,
            "leg": leg,
            "decision": decision,
            "reason": reason,
            "destination": destination,
            "actor": actor,
            "actor_name": actor_name,
            "signed_at": now_iso(),
        },
        check=check,
    )
    state = gate2_state(ledger, rule_id, version)
    if state.status != "waiting":
        ledger.write(
            event(
                rule_id,
                version,
                "gate2.completed",
                state.status,
                actor,
                signers={s.leg: s.actor_name for s in state.signatures},
            ),
        )
    return state


def revise_rejected(
    store: RuleStore,
    ledger: Ledger,
    rule_id: str,
    version: int,
    *,
    actor: str,
    actor_role: str,
    **changes: object,
) -> RuleVersion:
    """Turn a rejected version into a NEW draft. The rejected one is never edited."""
    state = gate2_state(ledger, rule_id, version)
    if state.status != "rejected":
        raise SignatureRefused(f"Version {version} was not rejected, so it is not revised here.")
    if state.destination == "closed":
        raise SignatureRefused(f"Version {version} was closed for good. {state.blocked_by}")
    rejected = store.get_version(rule_id, version)
    assert rejected is not None  # it carries signatures, and versions are never deleted
    fixed = {"rule_id", "version", "status", "share", "parent_version", "created_at", "created_by"}
    if fixed & set(changes):
        raise ValueError(f"These cannot be set on a revision: {sorted(fixed & set(changes))}")
    data = rejected.model_dump() | changes
    data |= {
        "version": max(v.version for v in store.list_versions(rule_id)) + 1,
        "status": RuleStatus.DRAFT,
        "share": None,
        "parent_version": version,
        "created_at": now_iso(),
        "created_by": actor,
    }
    return store.create_draft(RuleVersion(**data), actor=actor, role=actor_role)
