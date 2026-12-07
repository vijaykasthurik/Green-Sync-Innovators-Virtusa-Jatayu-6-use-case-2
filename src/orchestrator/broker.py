from dataclasses import dataclass, field
from typing import Any

from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack


class ScopeViolation(Exception):
    """Raised when an agent's context_scope would expose forbidden data."""


@dataclass
class PipelineState:
    """In-memory state of spans and context packs for a single trace."""

    trace_id: str
    spans: dict[str, dict[str, Any]] = field(default_factory=dict)
    span_owners: dict[str, str] = field(default_factory=dict)
    context_packs: dict[str, ContextPack] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


class ContextBroker:
    """Enforces context_scope boundaries in Python code before any agent call."""

    def assemble(
        self,
        scope: list[str],
        registry: ClauseRegistry,
        state: PipelineState,
        *,
        target_agent: str | None = None,
    ) -> dict[str, Any]:
        """Build the payload an agent is allowed to see.

        Raises ScopeViolation if a scope token would expose another agent's output
        where it must not (e.g., A2 seeing anything from A1 or raw clauses).
        """
        if not scope:
            raise ScopeViolation("context_scope cannot be empty")

        agent = (target_agent or "").lower()
        # Infer A2 strict mode if context_pack is in scope or target_agent == "a2"
        is_a2 = agent == "a2" or any(tok.startswith("context_pack:") for tok in scope)

        if is_a2:
            if len(scope) != 1 or not scope[0].startswith("context_pack:"):
                raise ScopeViolation(
                    f"A2 may only receive a single 'context_pack:<id>' scope, got {scope!r}"
                )

        payload: dict[str, Any] = {}
        for token in scope:
            if token == "clauses:raw":
                if agent == "a2":
                    raise ScopeViolation("A2 cannot access raw clauses outside a ContextPack")
                payload["clauses"] = [c.model_dump() for c in registry.clauses]
            elif token.startswith("context_pack:"):
                pack_id = token.split(":", 1)[1]
                pack = state.context_packs.get(pack_id)
                if pack is None:
                    raise ScopeViolation(f"Unknown context_pack: {pack_id}")
                # Defensive structural check: ensure nothing from A1 leaked into the pack
                blob = pack.model_dump_json().lower()
                for banned in ("a1_output", "extracted_obligation"):
                    if banned in blob:
                        raise ScopeViolation(f"ContextPack {pack_id} contains forbidden marker")
                payload["context_pack"] = pack
            elif token.startswith("span:"):
                span_id = token.split(":", 1)[1]
                owner = state.span_owners.get(span_id, "").lower()
                if agent == "a2":
                    raise ScopeViolation(
                        f"A2 cannot access span '{span_id}' (owner={owner or 'unknown'})"
                    )
                if agent == "a1":
                    raise ScopeViolation(f"A1 cannot access prior span '{span_id}'")
                if agent == "a4" and owner and owner != "a3":
                    raise ScopeViolation(f"A4 may only access A3 spans, got owner={owner}")
                if agent == "a5" and owner and owner not in ("a3", "a4"):
                    raise ScopeViolation(f"A5 may only access A3/A4 spans, got owner={owner}")
                if span_id not in state.spans:
                    raise ScopeViolation(f"Unknown span_id in scope: {span_id}")
                payload.setdefault("spans", {})[span_id] = state.spans[span_id]
            elif token.startswith("diff_report:"):
                if agent not in ("a6", ""):
                    raise ScopeViolation(f"Agent '{agent}' cannot access diff_report")
                key = token.split(":", 1)[1]
                if key not in state.extra:
                    raise ScopeViolation(f"Unknown diff_report: {key}")
                payload["diff_report"] = state.extra[key]
            else:
                raise ScopeViolation(f"Unrecognised scope token: {token!r}")

        return payload
