import json
import threading
from pathlib import Path

from src.agents.a1_extractor import (
    AllObligationsInvalidError,
    ExtractedObligation,
    QuarantinedObligation,
    _RawExtractionEnvelope,
    validate_extraction_items,
)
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
        self._quarantine_lock = threading.Lock()
        self._pending_quarantined: list[QuarantinedObligation] = []
        self.last_quarantined: list[QuarantinedObligation] = []

    def consume_quarantined(self) -> list[QuarantinedObligation]:
        """Drain per-item schema quarantine records produced since the last consume call."""
        with self._quarantine_lock:
            items = list(self._pending_quarantined)
            self._pending_quarantined.clear()
            return items

    def run(self, pack: ContextPack) -> list[ExtractedObligation]:
        """Independently extract obligations from ContextPack text only (identity-blind)."""
        if not pack.target_clauses:
            self.last_quarantined = []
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
            schema=_RawExtractionEnvelope,
        )
        assert isinstance(parsed, _RawExtractionEnvelope)
        resolved_model = usage.model or self.client.config.model

        results, quarantined = validate_extraction_items(
            parsed.obligations,
            pack.target_clauses,
            agent="a2",
            resolved_model=resolved_model,
            normalise_thresholds=False,
        )
        with self._quarantine_lock:
            self.last_quarantined = list(quarantined)
            self._pending_quarantined.extend(quarantined)

        if parsed.obligations and not results:
            verbs = ", ".join(repr(q.raw_action) for q in quarantined)
            raise AllObligationsInvalidError(
                self.slot,
                0,
                f"Every obligation in response failed validation (actions={verbs})",
                quarantined=quarantined,
            )
        return results
