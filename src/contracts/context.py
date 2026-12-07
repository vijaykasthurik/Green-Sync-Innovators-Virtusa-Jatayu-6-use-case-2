from pydantic import BaseModel, ConfigDict

from src.contracts.clause import Clause


class ContextPack(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pack_id: str  # "CP-<document_id slug>-<nnnn>"
    document_id: str
    target_clauses: list[Clause]  # the clauses under verification
    neighbour_clauses: list[Clause]  # one before, one after, for context
    defined_terms: dict[str, str]  # term -> definition, pulled from the document
    document_meta: dict[str, str]  # circular_no, dept_code, issue_date, subject
