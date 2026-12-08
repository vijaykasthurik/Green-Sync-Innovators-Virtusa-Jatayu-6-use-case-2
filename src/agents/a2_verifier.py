import json
from pathlib import Path

from src.agents.a1_extractor import ExtractedObligation, _RawExtractionResponse
from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.contracts.context import ContextPack

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a2_blind_verifier.md"
_IDENTITY_META_KEYS = frozenset(
    {"document_id", "circular_no", "pack_id", "storage_path", "pdf_sha256"}
)


class A2BlindVerifier:
    """Layer 3 A2 Blind Verifier: reads only a ContextPack, never A1's output."""

    name = "A2 · Blind Verifier"
    slot = "a2"

    def __init__(self, client: LLMClient | None = None) -> None:
        if client is not None:
            self.client = client
        else:
            configs = load_model_configs()
            self.client = LLMClient(slot="a2", config=configs["a2"])
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def run(self, pack: ContextPack) -> list[ExtractedObligation]:
        """Independently extract obligations from ContextPack text only (identity-blind)."""
        if not pack.target_clauses:
            return []

        targets: list[str] = []
        for idx, c in enumerate(pack.target_clauses, start=1):
            review_tag = (
                " [REVIEW REQUIRED: unverified/low-confidence fragments present]"
                if c.needs_human_review
                else ""
            )
            label = c.heading_path[-1] if c.heading_path else c.clause_id
            targets.append(f"[{idx}] ({label}){review_tag}\n{c.text}")
        neighbours = [f"- {c.text}" for c in pack.neighbour_clauses]
        meta_for_prompt = {
            k: v for k, v in pack.document_meta.items() if k not in _IDENTITY_META_KEYS
        }
        review_section = ""
        if pack.requires_review or pack.review_reasons:
            reasons_txt = "; ".join(pack.review_reasons) or "flagged target clause(s)"
            review_section = f"REVIEW WARNINGS:\nrequires_review=True; reasons={reasons_txt}\n\n"
        user_payload = (
            f"DOCUMENT META:\n{json.dumps(meta_for_prompt, sort_keys=True)}\n\n"
            f"DEFINED TERMS:\n{json.dumps(pack.defined_terms, sort_keys=True)}\n\n"
            f"{review_section}"
            f"NEIGHBOUR CLAUSES:\n" + ("\n".join(neighbours) if neighbours else "(none)") + "\n\n"
            "TARGET CLAUSES:\n" + "\n\n".join(targets)
        )

        parsed, usage = self.client.complete(
            self._system_prompt,
            user_payload,
            schema=_RawExtractionResponse,
        )
        assert isinstance(parsed, _RawExtractionResponse)
        resolved_model = usage.model or self.client.config.model

        results: list[ExtractedObligation] = []
        for item in parsed.obligations:
            if 1 <= item.clause_index <= len(pack.target_clauses):
                cid = pack.target_clauses[item.clause_index - 1].clause_id
            else:
                cid = pack.target_clauses[0].clause_id
            results.append(
                ExtractedObligation(
                    quote=item.quote,
                    clause_id=cid,
                    subject=item.subject,
                    action=item.action,
                    condition=item.condition,
                    threshold=item.threshold,
                    exceptions=item.exceptions,
                    effective_date=item.effective_date,
                    model_used=resolved_model,
                )
            )
        return results
