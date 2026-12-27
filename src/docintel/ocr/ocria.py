"""Optional LiteParse ocria-nano OCR engine and B0 fragment adapter.

OCR weights ``ocria-nano@1.5.0`` are under a modified Open RAIL-M licence: free
for research, personal use and organisations under USD 2M revenue and funding.
Production use by a larger organisation needs a commercial licence. The system
runs fully on the Apache-2.0 RapidOCR path by changing one config value.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pymupdf

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.ocr.base import OcrResult, assemble_ocr_table, extract_region_crop
from src.docintel.ocr.lexical import validate_ocr_lexically

OCRIA_MODEL_NAME = "ocria-nano"
OCRIA_MODEL_VERSION = "1.5.0"
_MIN_UNIT_CONFIDENCE = 0.85

# Pinned SHA-256 digests for the ocria-nano@1.5.0 weight package (weights are not committed).
OCRIA_NANO_SHA256: dict[str, str] = {
    "LICENSE": "f1cee1fc810a9ba0553df347ca1238eb43efb4c9c87f590a8b17a06af6dcfd46",
    "det.meta.json": "ada6b3c5de0800eb43fa81dbec714d47cd2a712a22952ef23cf38c805b27350e",
    "det.onnx": "1b02389ed66947eedf208dbf8547491d8c03a929b4e17b9529a9b601a21f7f83",
    "manifest.json": "141e74c4b8bf7f793d83e80cb4a6904297ceceec269e4f1928147fd14de937eb",
    "rec_cjk.charset.json": "0e48eca81c1c0afa5a3e081fdf5fcbdc669e746e7e0a7f264e85ac76c496035b",
    "rec_cjk.meta.json": "955ab1af09fed77c7da9449693e4a1aab79ca50c9fb258a4c431e9acec0e21dd",
    "rec_cjk.onnx": "369272ef08815c473f99c54f7835ccb9efe3c30f44ae0ee140cd30cf04bfd266",
    "rec_latin.charset.json": "28750343723775058ac5f5455bca5d23bd31a9f93d887ae70260e3ac029988d0",
    "rec_latin.meta.json": "955ab1af09fed77c7da9449693e4a1aab79ca50c9fb258a4c431e9acec0e21dd",
    "rec_latin.onnx": "5e97fcd6a2ce80dc0dbf7f5765d1536344dd6f89bb83444861b6d9432940db10",
    "rec_latin.u8.onnx": "30cae919d054ab25a4cd161d268b3c8b54001d5a360fccb5a7c7385be3874508",
    "rec_rtl.charset.json": "8ad9b8f6c1bdc17b42a2351948e84a73c487f5bed7f783bc5e8474efad126a80",
    "rec_rtl.meta.json": "1094046ecf470064c93cf757f569691e81f664fb62fbd1cbca0cc8421dd8c488",
    "rec_rtl.onnx": "672586fdadcd5666887eafa9b58809644ec2e6d966884b3fcb16f2dfe6ed1637",
    "rec_world.charset.json": "ebfd39142cec3f267eda2b81b42966ac9b0f73841a52285770f4db40a016d689",
    "rec_world.meta.json": "955ab1af09fed77c7da9449693e4a1aab79ca50c9fb258a4c431e9acec0e21dd",
    "rec_world.onnx": "48ecf28f1643f8a606e9fb15a523ef5480bc69d552a6fff70062262286ad588a",
    "router.onnx": "daccb2e3ce3891b7cb95037ada3861e05fd288d7678d2a1e662d9483e04dd361",
    "runtime/onnxruntime.dll": "cb2fa518b18356617f6f9f460c012501da2819ec7e5c1d80bd8f5de20492db0c",
    "tablenet.onnx": "29835cbe0fb30eef1594b255fa474d2bffc261c01439dd6a6c4b8bb38aedfeba",
    "tablenet_axial.bin": "de72d28d308d8fac68c7d7277312abab36ba35a2c53fd71c79bdf6f149727921",
}


class OcriaUnavailableError(RuntimeError):
    """Raised when ocria-nano cannot run cleanly so the cascade can fall back."""


@dataclass(frozen=True)
class OcriaAvailability:
    """Explicit readiness check result for ocria-nano."""

    available: bool
    reason: str | None = None
    model_dir: Path | None = None


def default_ocria_model_dir() -> Path:
    """Return LiteParse's default cache directory for ocria-nano weights."""
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "liteparse" / "models" / OCRIA_MODEL_NAME
        return Path.home() / "AppData" / "Local" / "liteparse" / "models" / OCRIA_MODEL_NAME
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
    return base / "liteparse" / "models" / OCRIA_MODEL_NAME


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def check_ocria_weights(model_dir: Path | str | None = None) -> OcriaAvailability:
    """Verify liteparse installation, weights presence, manifest version, and SHA-256 digests."""
    try:
        import liteparse  # noqa: F401
    except ImportError:
        return OcriaAvailability(
            available=False,
            reason="liteparse package unavailable (install optional extra 'ocria')",
            model_dir=None,
        )

    target_dir = Path(model_dir) if model_dir is not None else default_ocria_model_dir()
    if not target_dir.is_dir():
        return OcriaAvailability(
            available=False,
            reason=f"ocria-nano weights absent at {target_dir}",
            model_dir=target_dir,
        )

    expected = {
        rel: sha
        for rel, sha in OCRIA_NANO_SHA256.items()
        if os.name == "nt" or not rel.endswith(".dll")
    }
    missing = [rel for rel in expected if not (target_dir / rel).is_file()]
    if missing:
        sample = ", ".join(missing[:3])
        return OcriaAvailability(
            available=False,
            reason=f"ocria-nano weights incomplete at {target_dir} (missing: {sample})",
            model_dir=target_dir,
        )

    manifest_path = target_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = manifest.get("version")
        if version != OCRIA_MODEL_VERSION:
            return OcriaAvailability(
                available=False,
                reason=(
                    f"ocria-nano version mismatch: expected {OCRIA_MODEL_VERSION}, got {version!r}"
                ),
                model_dir=target_dir,
            )
    except Exception as exc:
        return OcriaAvailability(
            available=False,
            reason=f"ocria-nano invalid manifest.json: {exc}",
            model_dir=target_dir,
        )

    for rel, expected_sha in expected.items():
        actual_sha = _sha256_file(target_dir / rel)
        if actual_sha != expected_sha:
            return OcriaAvailability(
                available=False,
                reason=(
                    f"ocria-nano checksum mismatch for {rel}: "
                    f"expected {expected_sha[:12]}, got {actual_sha[:12]}"
                ),
                model_dir=target_dir,
            )

    return OcriaAvailability(available=True, reason=None, model_dir=target_dir)


def _clamp_bbox(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    page_size: tuple[float, float] | None,
) -> tuple[float, float, float, float]:
    if page_size is not None:
        pw, ph = page_size
        x0 = min(max(0.0, x0), pw)
        y0 = min(max(0.0, y0), ph)
        x1 = min(max(x0, x1), pw)
        y1 = min(max(y0, y1), ph)
    else:
        x1 = max(x0, x1)
        y1 = max(y0, y1)
    return (round(float(x0), 4), round(float(y0), 4), round(float(x1), 4), round(float(y1), 4))


def text_items_to_ocr_results(
    items: Sequence[Any],
    *,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    page_size: tuple[float, float] | None = None,
) -> list[OcrResult]:
    """Map LiteParse OCR TextItems to Track A OcrResult units.

    Strictly rejects native PDF text items (``confidence is None`` when
    ``font_name != "OCR"``) and raises if an OCR item omits confidence.
    Model confidences are preserved verbatim and never coerced to ``1.0``.
    """
    results: list[OcrResult] = []
    for item in items:
        font_name = getattr(item, "font_name", None)
        conf = getattr(item, "confidence", None)
        if conf is None:
            if font_name == "OCR":
                raise OcriaUnavailableError("ocria-nano emitted OCR TextItem with confidence=None")
            # Ignore native PDF text items: only Track A extracts native text via PyMuPDF.
            continue

        text = str(getattr(item, "text", "")).strip()
        if not text:
            continue

        x = float(item.x)
        y = float(item.y)
        w = float(item.width)
        h = float(item.height)
        conf_f = float(conf)
        if not (0.0 <= conf_f <= 1.0):
            raise OcriaUnavailableError(
                f"ocria-nano emitted out-of-range confidence {conf_f!r} for {text!r}"
            )

        bbox = _clamp_bbox(
            offset_x + x,
            offset_y + y,
            offset_x + x + w,
            offset_y + y + h,
            page_size,
        )
        results.append(OcrResult(text=text, bbox=bbox, confidence=conf_f))
    return results


def text_items_to_fragments(
    items: Sequence[Any],
    *,
    page: int,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    page_size: tuple[float, float] | None = None,
    engine_name: str = OCRIA_MODEL_NAME,
    min_confidence: float = _MIN_UNIT_CONFIDENCE,
) -> list[TextFragment]:
    """Convert LiteParse OCR TextItems directly to validated TextFragments (B0 adapter)."""
    from src.docintel.ocr.cascade import unit_confidence_warnings

    ocr_results = text_items_to_ocr_results(
        items,
        offset_x=offset_x,
        offset_y=offset_y,
        page_size=page_size,
    )
    if not ocr_results:
        return []

    table = assemble_ocr_table(ocr_results)
    lex_updates, _ = validate_ocr_lexically(ocr_results, table=table)
    fragments: list[TextFragment] = []
    for idx, res in enumerate(ocr_results):
        unit_low, unit_warns = unit_confidence_warnings(res, min_line_confidence=min_confidence)
        lex_warns, lex_checks = lex_updates.get(idx, ([], ()))
        combined_warns = tuple(dict.fromkeys([*unit_warns, *lex_warns]))
        has_lex_doubt = bool(lex_warns)
        fragments.append(
            TextFragment(
                text=res.text,
                page=page,
                bbox=res.bbox,
                source=SourceKind.OCR,
                confidence=res.confidence,
                ocr_engine=engine_name,
                block_index=idx,
                warnings=combined_warns,
                low_confidence=unit_low,
                lexical_doubt=has_lex_doubt,
                lexical_checks=lex_checks,
                groundable=not (unit_low or has_lex_doubt or bool(combined_warns)),
            )
        )
    return fragments


@lru_cache(maxsize=4)
def _get_liteparse(dpi: int):
    from liteparse import LiteParse

    return LiteParse(
        ocr_enabled=True,
        ocr_backend=OCRIA_MODEL_NAME,
        dpi=dpi,
        quiet=True,
    )


def _crop_to_image_only_pdf(
    img: np.ndarray,
    region: tuple[float, float, float, float],
) -> tuple[bytes, float, float]:
    """Render an already-cropped image region as a 1-page image-only PDF (0 native text)."""
    crop, _, _ = extract_region_crop(img, region)
    rx0, ry0, rx1, ry1 = region
    rw = max(1.0, float(rx1 - rx0))
    rh = max(1.0, float(ry1 - ry0))
    ok, encoded = cv2.imencode(".png", cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
    if not ok:
        raise OcriaUnavailableError("failed to PNG-encode cropped OCR region")

    doc = pymupdf.open()
    try:
        pg = doc.new_page(width=rw, height=rh)
        pg.insert_image(pymupdf.Rect(0, 0, rw, rh), stream=encoded.tobytes())
        return doc.tobytes(), rx0, ry0
    finally:
        doc.close()


class OcriaEngine:
    """LiteParse ocria-nano OCR engine implementing Track A's OcrEngine protocol."""

    name: str = OCRIA_MODEL_NAME

    def __init__(
        self,
        *,
        model_dir: Path | str | None = None,
        dpi: int = 200,
    ) -> None:
        self.model_dir = Path(model_dir) if model_dir is not None else None
        self.dpi = int(dpi)
        self._verified_availability: OcriaAvailability | None = None

    def check_availability(self, *, force: bool = False) -> OcriaAvailability:
        """Return cached or freshly verified availability and failure reason."""
        if force or self._verified_availability is None:
            self._verified_availability = check_ocria_weights(self.model_dir)
        return self._verified_availability

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        """Run ocria-nano over a cropped Track A OCR region and map results to page coordinates."""
        avail = self.check_availability()
        if not avail.available:
            raise OcriaUnavailableError(avail.reason or "ocria-nano unavailable")

        pdf_bytes, rx0, ry0 = _crop_to_image_only_pdf(img, region)
        try:
            parser = _get_liteparse(self.dpi)
            parsed = parser.parse(pdf_bytes)
        except Exception as exc:
            raise OcriaUnavailableError(
                f"ocria-nano ONNX/runtime execution failed: {exc}"
            ) from exc

        results: list[OcrResult] = []
        for page in parsed.pages:
            # Never read page.text, page.markdown, or is_complex() — only OCR TextItems.
            results.extend(
                text_items_to_ocr_results(
                    page.text_items,
                    offset_x=rx0,
                    offset_y=ry0,
                )
            )
        return results
