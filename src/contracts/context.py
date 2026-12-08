from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.clause import Clause


class ContextPack(BaseModel):
    """Isolated verification context exposed to A2 without any A1 outputs."""

    model_config = ConfigDict(extra="forbid")

    pack_id: str
    document_id: str
    target_clauses: list[Clause]
    neighbour_clauses: list[Clause]
    defined_terms: dict[str, str]
    document_meta: dict[str, str]
    requires_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_review_flags(self) -> "ContextPack":
        """Propagate target clause review status and reasons to the ContextPack boundary."""
        flagged_targets = [
            c
            for c in self.target_clauses
            if c.requires_review
            or any(
                not f.groundable or f.low_confidence or f.lexical_doubt or bool(f.warnings)
                for f in c.fragments
            )
        ]
        if flagged_targets:
            self.requires_review = True
            derived: list[str] = []
            for clause in flagged_targets:
                if clause.review_reasons:
                    derived.extend(clause.review_reasons)
                else:
                    for frag in clause.fragments:
                        if frag.warnings:
                            derived.extend(frag.warnings)
                        elif frag.low_confidence:
                            derived.append(f"confidence: {frag.confidence:.4f} below floor")
                        elif not frag.groundable:
                            derived.append("non-groundable fragment")
            self.review_reasons = list(dict.fromkeys([*self.review_reasons, *derived]))
        return self
