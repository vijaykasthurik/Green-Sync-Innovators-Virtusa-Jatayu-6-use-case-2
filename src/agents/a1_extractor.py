import re
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.contracts.clause import Clause
from src.contracts.errors import AgentError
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


def date_written_as_threshold(quote: str, threshold: ThresholdSpec | None) -> date | None:
    """The day, when a reader put a calendar date where a limit belongs (20270401 "days")."""
    value = threshold.value if threshold is not None else None
    if not isinstance(value, (int, float)) or value != int(value):
        return None
    digits = str(int(value))
    if len(digits) != 8 or digits in quote.replace(",", ""):  # the text itself states the number
        return None
    try:
        day = datetime.strptime(digits, "%Y%m%d").date()
    except ValueError:
        return None
    return day if 1990 <= day.year <= 2100 else None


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


class _RawExtractionEnvelope(BaseModel):
    obligations: list[Any] = Field(default_factory=list)


class QuarantinedObligation(BaseModel):
    agent: str
    clause_id: str
    clause_index: int | None = None
    quote: str = ""
    raw_action: Any = None
    error: str
    raw_item: dict[str, Any] = Field(default_factory=dict)


class AllObligationsInvalidError(AgentError):
    """Raised when every obligation in an extraction response fails per-item validation."""

    def __init__(
        self,
        slot: str,
        attempts: int,
        detail: str,
        *,
        quarantined: list[QuarantinedObligation] | None = None,
    ) -> None:
        super().__init__(slot, attempts, detail)
        self.quarantined: list[QuarantinedObligation] = list(quarantined or [])


def validate_extraction_items(
    raw_items: list[Any],
    clauses: list[Clause],
    *,
    agent: str,
    resolved_model: str,
    normalise_thresholds: bool = False,
) -> tuple[list[ExtractedObligation], list[QuarantinedObligation]]:
    """Validate obligations per item so valid neighbours survive one invalid verb."""
    results: list[ExtractedObligation] = []
    quarantined: list[QuarantinedObligation] = []
    fallback_cid = clauses[0].clause_id if clauses else ""
    for raw in raw_items:
        raw_dict = raw if isinstance(raw, dict) else None
        raw_idx = raw_dict.get("clause_index") if raw_dict is not None else None
        if (
            isinstance(raw_idx, int)
            and not isinstance(raw_idx, bool)
            and 1 <= raw_idx <= len(clauses)
        ):
            cid = clauses[raw_idx - 1].clause_id
        else:
            cid = fallback_cid
        try:
            item = _RawObligationItem.model_validate(raw)
        except ValidationError as exc:
            err_parts = [
                f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', '')}"
                for err in exc.errors()
            ]
            quarantined.append(
                QuarantinedObligation(
                    agent=agent,
                    clause_id=cid,
                    clause_index=(
                        raw_idx
                        if isinstance(raw_idx, int) and not isinstance(raw_idx, bool)
                        else None
                    ),
                    quote=str(raw_dict.get("quote") or "") if raw_dict is not None else str(raw),
                    raw_action=raw_dict.get("action") if raw_dict is not None else None,
                    error="; ".join(err_parts) or str(exc),
                    raw_item=dict(raw_dict) if raw_dict is not None else {"raw": raw},
                )
            )
            continue

        thresh = (
            normalise_indian_threshold(item.quote, item.threshold)
            if normalise_thresholds
            else item.threshold
        )
        day = date_written_as_threshold(item.quote, thresh)
        if day is not None:
            thresh = None
        results.append(
            ExtractedObligation(
                quote=item.quote,
                clause_id=cid,
                subject=item.subject,
                action=item.action,
                condition=item.condition,
                threshold=thresh,
                exceptions=item.exceptions,
                effective_date=item.effective_date or day,
                model_used=resolved_model,
            )
        )
    return results, quarantined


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
        self._quarantine_lock = threading.Lock()
        self._pending_quarantined: list[QuarantinedObligation] = []
        self.last_quarantined: list[QuarantinedObligation] = []

    def consume_quarantined(self) -> list[QuarantinedObligation]:
        """Drain per-item schema quarantine records produced since the last consume call."""
        with self._quarantine_lock:
            items = list(self._pending_quarantined)
            self._pending_quarantined.clear()
            return items

    def run(
        self,
        clauses: list[Clause],
        *,
        disagreement_hint: str | None = None,
        use_cache: bool | None = None,
        retry_on_invalid_json: bool = True,
    ) -> list[ExtractedObligation]:
        if not clauses:
            self.last_quarantined = []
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
            schema=_RawExtractionEnvelope,
            use_cache=use_cache,
            retry_on_invalid_json=retry_on_invalid_json,
        )
        assert isinstance(parsed, _RawExtractionEnvelope)
        resolved_model = usage.model or self.client.config.model

        results, quarantined = validate_extraction_items(
            parsed.obligations,
            clauses,
            agent="a1",
            resolved_model=resolved_model,
            normalise_thresholds=True,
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
