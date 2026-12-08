from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.enums import SourceKind


class TextFragment(BaseModel):
    """One piece of extracted text on a single page with bounding-box provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float]
    source: SourceKind
    confidence: float = Field(ge=0.0, le=1.0)
    ocr_engine: str | None = None
    block_index: int = Field(ge=0)
    warnings: tuple[str, ...] = ()
    low_confidence: bool = False
    lexical_doubt: bool = False
    lexical_checks: tuple[str, ...] = ()
    groundable: bool = True

    @model_validator(mode="after")
    def _validate_source_invariants(self) -> "TextFragment":
        if self.source is SourceKind.NATIVE:
            if self.confidence != 1.0:
                raise ValueError(
                    f"NATIVE TextFragment requires confidence == 1.0, got {self.confidence}"
                )
            if self.ocr_engine is not None:
                raise ValueError(
                    f"NATIVE TextFragment requires ocr_engine is None, got {self.ocr_engine!r}"
                )
            if self.low_confidence or self.lexical_doubt:
                raise ValueError(
                    "NATIVE TextFragment cannot carry OCR doubt or low_confidence flags"
                )
        elif self.source is SourceKind.OCR:
            if not (self.ocr_engine and self.ocr_engine.strip()):
                raise ValueError("OCR TextFragment requires a non-empty ocr_engine")
        if self.low_confidence or self.lexical_doubt or bool(self.warnings):
            object.__setattr__(self, "groundable", False)
        return self
