from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class ProfileField(BaseModel):
    field: str
    value: str | int | float | bool
    type: Literal["string", "number", "boolean", "date", "enum"]
    as_of: date
    source: str
    version: int = 1


class BankProfile(BaseModel):
    """Typed, versioned bank profile supporting historical replay via as_of."""

    fields: dict[str, ProfileField] = Field(default_factory=dict)
    history: list[ProfileField] = Field(default_factory=list)
    is_synthetic: bool = False

    def set_field(self, pf: ProfileField) -> None:
        if pf.field in self.fields:
            self.history.append(self.fields[pf.field])
        self.history.append(pf)
        self.fields[pf.field] = pf

    def get(self, name: str, as_of: date | None = None) -> ProfileField | None:
        if as_of is None:
            return self.fields.get(name)

        candidates = [item for item in self.history if item.field == name and item.as_of <= as_of]
        current = self.fields.get(name)
        if current is not None and current.field == name and current.as_of <= as_of:
            candidates.append(current)
        if not candidates:
            return None
        return max(candidates, key=lambda item: (item.as_of, item.version))


def synthetic_kvb_profile() -> BankProfile:
    """Return a clearly labelled SYNTHETIC KVB bank profile for offline testing/demo."""
    src = "SYNTHETIC_KVB_PROFILE"
    entries = [
        ProfileField(
            field="bank_category",
            value="scheduled_commercial_bank",
            type="enum",
            as_of=date(2026, 1, 1),
            source=src,
            version=1,
        ),
        ProfileField(
            field="borrower_class",
            value="MSE",
            type="enum",
            as_of=date(2026, 1, 1),
            source=src,
            version=1,
        ),
        ProfileField(
            field="purpose",
            value="business",
            type="enum",
            as_of=date(2026, 1, 1),
            source=src,
            version=1,
        ),
        ProfileField(
            field="asset_size_crore",
            value=112000,
            type="number",
            as_of=date(2026, 3, 31),
            source=src,
            version=1,
        ),
        ProfileField(
            field="offers_floating_rate_mse_loans",
            value=True,
            type="boolean",
            as_of=date(2026, 1, 1),
            source=src,
            version=1,
        ),
    ]
    return BankProfile(
        fields={e.field: e for e in entries},
        history=list(entries),
        is_synthetic=True,
    )
