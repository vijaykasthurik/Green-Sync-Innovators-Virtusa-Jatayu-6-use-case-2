from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.contracts.enums import SourceKind


class TextFragment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    page: int = Field(ge=1)  # 1-based, as a human counts pages
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2 in PDF points, origin top-left
    source: SourceKind  # native | ocr
    confidence: float = Field(ge=0.0, le=1.0)  # 1.0 for NATIVE, engine score for OCR
    ocr_engine: str | None = None  # "paddle-ppstructure-v3" | "rapidocr" | None
    block_index: int  # reading order within the page, 0-based
    groundable: bool = True
    low_confidence: bool = False
    lexical_doubt: bool = False

    @model_validator(mode="after")
    def _validate_source_invariants(self) -> "TextFragment":
        if self.source == SourceKind.NATIVE:
            if self.confidence != 1.0:
                raise ValueError(
                    f"NATIVE TextFragment requires confidence == 1.0, got {self.confidence}"
                )
            if self.ocr_engine is not None:
                raise ValueError(
                    f"NATIVE TextFragment requires ocr_engine is None, got {self.ocr_engine!r}"
                )
        elif self.source == SourceKind.OCR:
            if self.confidence >= 1.0:
                raise ValueError(
                    f"OCR TextFragment requires confidence < 1.0, got {self.confidence}"
                )
            if not (self.ocr_engine and self.ocr_engine.strip()):
                raise ValueError("OCR TextFragment requires a non-empty ocr_engine")
        return self
