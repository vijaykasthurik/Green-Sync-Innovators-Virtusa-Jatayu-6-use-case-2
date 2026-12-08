from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.enums import SourceKind


class TextFragment(BaseModel):
    """One piece of extracted text on a single page with bounding-box provenance."""

    model_config = ConfigDict(frozen=True)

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
    def _consistent(self) -> "TextFragment":
        if self.source is SourceKind.NATIVE:
            if (
                self.confidence != 1.0
                or self.ocr_engine is not None
                or self.low_confidence
                or self.lexical_doubt
            ):
                raise ValueError(
                    "native fragments have confidence 1.0, no engine, and cannot carry OCR doubt"
                )
        else:
            if self.ocr_engine is None:
                raise ValueError("ocr fragments must name their engine")
        if self.low_confidence or self.lexical_doubt or bool(self.warnings):
            object.__setattr__(self, "groundable", False)
        return self
