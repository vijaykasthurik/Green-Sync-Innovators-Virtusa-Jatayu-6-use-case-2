import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.contracts.clause import Clause
from src.contracts.obligation import ThresholdSpec

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a1_extractor.md"
_INDIAN_DENOM_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:,\d+)*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr)\b",
    re.IGNORECASE,
)


def normalise_indian_threshold(quote: str, threshold: ThresholdSpec | None) -> ThresholdSpec | None:
    """Correct 10x/unscaled lakh/crore magnitude slips when quote has one clear Indian amount."""
    if threshold is None or not isinstance(threshold.value, (int, float)):
        return threshold
    unit = (threshold.unit or "").strip().lower()
    if any(k in unit for k in ("lakh", "lac", "crore", "cr")):
        return threshold
    if unit and unit not in ("inr", "rs", "rs.", "rupees", "₹"):
        return threshold

    matches = _INDIAN_DENOM_RE.findall(quote)
    if len(matches) != 1:
        return threshold
    raw_num, denom = matches[0]
    base = float(raw_num.replace(",", ""))
    mult = 10_000_000.0 if denom.lower().startswith("c") else 100_000.0
    expected = base * mult
    val = float(threshold.value)
    if val != expected and (
        val == base or any(abs(val * f - expected) < 1e-6 for f in (10.0, 100.0, 0.1, 0.01))
    ):
        clean_val: int | float = int(expected) if expected.is_integer() else expected
        return threshold.model_copy(update={"value": clean_val, "unit": threshold.unit or "INR"})
    return threshold


class ExtractedObligation(BaseModel):
    quote: str  # EXACT verbatim, from the clause
    clause_id: str
    subject: str
    action: Literal["require", "prohibit", "permit", "report", "disclose"]
    condition: str | None = None
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_date: date | None = None
    model_used: str = ""


class _RawObligationItem(BaseModel):
    clause_index: int
    quote: str
    subject: str
    action: Literal["require", "prohibit", "permit", "report", "disclose"]
    condition: str | None = None
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    effective_date: date | None = None


class _RawExtractionResponse(BaseModel):
    obligations: list[_RawObligationItem] = Field(default_factory=list)


class A1Extractor:
    """Layer 3 A1 Extractor: reads clauses and produces obligations with exact quotes."""

    name = "A1 · Extractor"
    slot = "a1"

    def __init__(self, client: LLMClient | None = None) -> None:
        if client is not None:
            self.client = client
        else:
            configs = load_model_configs()
            self.client = LLMClient(slot="a1", config=configs["a1"])
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def run(
        self,
        clauses: list[Clause],
        *,
        disagreement_hint: str | None = None,
    ) -> list[ExtractedObligation]:
        if not clauses:
            return []

        lines = [
            f"[{idx}] ({c.heading_path[-1] if c.heading_path else c.clause_id})\n{c.text}"
            for idx, c in enumerate(clauses, start=1)
        ]
        user_msg = "\n\n".join(lines)
        if disagreement_hint:
            user_msg += f"\n\nPrior comparator disagreement to re-examine:\n{disagreement_hint}"

        parsed, usage = self.client.complete(
            self._system_prompt,
            user_msg,
            schema=_RawExtractionResponse,
        )
        assert isinstance(parsed, _RawExtractionResponse)
        resolved_model = usage.model or self.client.config.model

        results: list[ExtractedObligation] = []
        for item in parsed.obligations:
            if 1 <= item.clause_index <= len(clauses):
                cid = clauses[item.clause_index - 1].clause_id
            else:
                cid = clauses[0].clause_id
            results.append(
                ExtractedObligation(
                    quote=item.quote,
                    clause_id=cid,
                    subject=item.subject,
                    action=item.action,
                    condition=item.condition,
                    threshold=normalise_indian_threshold(item.quote, item.threshold),
                    exceptions=item.exceptions,
                    effective_date=item.effective_date,
                    model_used=resolved_model,
                )
            )
        return results
