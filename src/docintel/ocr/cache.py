import hashlib
import json
from pathlib import Path

import numpy as np

from src.contracts.settings import settings
from src.docintel.ocr.base import OcrResult


def compute_ocr_cache_key(
    img: np.ndarray,
    region: tuple[float, float, float, float],
    engine_name: str,
) -> str:
    """Compute SHA-256 cache key from contiguous image bytes, shape, region, and engine."""
    contiguous = np.ascontiguousarray(img)
    hasher = hashlib.sha256()
    hasher.update(contiguous.tobytes())
    hasher.update(f"|{contiguous.shape}|{contiguous.dtype}|".encode())
    hasher.update(
        f"{region[0]:.3f},{region[1]:.3f},{region[2]:.3f},{region[3]:.3f}|{engine_name}|per_unit_v2".encode()
    )
    return hasher.hexdigest()


class OcrCache:
    """Disk-backed JSON cache of OCR results keyed by SHA-256(image + region + engine)."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self.cache_dir = cache_dir or (settings.ocr_cache_dir / "track_a")

    def _entry_path(self, key: str) -> Path:
        return self.cache_dir / f"{key}.json"

    def get(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
        engine_name: str,
    ) -> list[OcrResult] | None:
        key = compute_ocr_cache_key(img, region, engine_name)
        path = self._entry_path(key)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return [OcrResult.model_validate(item) for item in raw]
        except Exception:
            return None

    def put(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
        engine_name: str,
        results: list[OcrResult],
    ) -> Path:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        key = compute_ocr_cache_key(img, region, engine_name)
        path = self._entry_path(key)
        payload = [r.model_dump() for r in results]
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path
