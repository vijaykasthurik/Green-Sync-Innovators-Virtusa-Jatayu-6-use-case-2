from src.docintel.ocr.base import OcrEngine, OcrResult
from src.docintel.ocr.cache import OcrCache, compute_ocr_cache_key
from src.docintel.ocr.cascade import (
    CascadeResult,
    CascadeTrace,
    GateResult,
    OcrCascade,
    OcrEscalation,
    create_cascade,
    quality_gate,
    select_best_ocr_attempt,
    select_best_ocr_attempt_with_reason,
    should_run_fallback,
    unit_confidence_warnings,
)
from src.docintel.ocr.doctr import DoctrEngine
from src.docintel.ocr.lexical import (
    ColumnVocabSummary,
    LexicalFinding,
    LexicalReport,
    check_char_shape_heuristics,
    check_closed_set_column,
    check_column_consistency,
    validate_ocr_lexically,
)
from src.docintel.ocr.paddle import PaddleEngine
from src.docintel.ocr.rapid import RapidEngine

__all__ = [
    "CascadeResult",
    "CascadeTrace",
    "ColumnVocabSummary",
    "DoctrEngine",
    "GateResult",
    "LexicalFinding",
    "LexicalReport",
    "OcrCache",
    "OcrCascade",
    "OcrEngine",
    "OcrEscalation",
    "OcrResult",
    "PaddleEngine",
    "RapidEngine",
    "check_char_shape_heuristics",
    "check_closed_set_column",
    "check_column_consistency",
    "compute_ocr_cache_key",
    "create_cascade",
    "quality_gate",
    "select_best_ocr_attempt",
    "select_best_ocr_attempt_with_reason",
    "should_run_fallback",
    "unit_confidence_warnings",
    "validate_ocr_lexically",
]
