from typing import Literal

from pydantic import BaseModel, Field

from src.checks.c1_grounding import GroundingResult
from src.contracts.obligation import Obligation

AgreedOn = Literal["first_pass", "after_retry_1", "after_retry_2", "human_resolved"]


class VerificationRecord(BaseModel):
    method: Literal["maker_checker"] = "maker_checker"
    agreed_on: AgreedOn
    resolved_by: str
    a1_grounding: list[GroundingResult] = Field(default_factory=list)
    a2_grounding: list[GroundingResult] = Field(default_factory=list)


class RegisteredObligation(BaseModel):
    obligation_id: str
    version: int
    obligation: Obligation
    verification: VerificationRecord


class VerifiedObligationRegistry:
    """Explicit Layer 3 -> Layer 4 stage storing versioned, verified obligations."""

    def __init__(self) -> None:
        self._by_id: dict[str, list[RegisteredObligation]] = {}

    def register(
        self,
        ob: Obligation,
        verification: VerificationRecord,
    ) -> RegisteredObligation:
        versions = self._by_id.setdefault(ob.obligation_id, [])
        entry = RegisteredObligation(
            obligation_id=ob.obligation_id,
            version=ob.version,
            obligation=ob,
            verification=verification,
        )
        versions.append(entry)
        return entry

    def get_versions(self, obligation_id: str) -> list[RegisteredObligation]:
        return list(self._by_id.get(obligation_id, []))

    def get(self, obligation_id: str, version: int | None = None) -> RegisteredObligation | None:
        versions = self._by_id.get(obligation_id)
        if not versions:
            return None
        if version is None:
            return versions[-1]
        for entry in versions:
            if entry.version == version:
                return entry
        return None

    def all_latest(self) -> list[RegisteredObligation]:
        return [versions[-1] for versions in self._by_id.values() if versions]

    def add_correction_version(
        self,
        obligation_id: str,
        updated_ob: Obligation,
        *,
        resolved_by: str,
    ) -> RegisteredObligation:
        versions = self._by_id.get(obligation_id)
        if not versions:
            raise KeyError(f"Obligation '{obligation_id}' is not registered")
        prev = versions[-1]
        next_version = prev.version + 1
        versioned_ob = updated_ob.model_copy(
            update={"version": next_version, "verified_by": "human"}
        )
        ver = VerificationRecord(
            method="maker_checker",
            agreed_on="human_resolved",
            resolved_by=resolved_by,
            a1_grounding=prev.verification.a1_grounding,
            a2_grounding=prev.verification.a2_grounding,
        )
        entry = RegisteredObligation(
            obligation_id=obligation_id,
            version=next_version,
            obligation=versioned_ob,
            verification=ver,
        )
        versions.append(entry)
        return entry
