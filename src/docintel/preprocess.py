from functools import lru_cache

import cv2
import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR

from src.contracts.enums import PageBucket
from src.docintel.router import PageDecision

_SCANNED_OR_UNTRUSTWORTHY_REASONS = frozenset(
    {
        "outlined text",
        "image-only page",
        "garbled text layer",
        "bad encoding",
        "almost no text coverage",
    }
)


@lru_cache(maxsize=1)
def _get_angle_classifier_ocr() -> RapidOCR:
    return RapidOCR()


def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_RGBA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)


def _rotate_upright(img: np.ndarray, detected_clockwise_deg: int) -> np.ndarray:
    if detected_clockwise_deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if detected_clockwise_deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if detected_clockwise_deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    return img


def should_preprocess(decision: PageDecision, is_scanned_doc: bool) -> bool:
    """Return True only on the scanned document path or low-text untrustworthy OCR pages."""
    if is_scanned_doc:
        return True
    return (
        decision.bucket is PageBucket.OCR_NEEDED
        and decision.reason in _SCANNED_OR_UNTRUSTWORTHY_REASONS
    )


def render(page: pymupdf.Page, dpi: int = 300) -> np.ndarray:
    """Render one single PDF page to an RGB uint8 numpy array."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    return arr.copy()


def detect_rotation(img: np.ndarray) -> int:
    """Detect clockwise rotation (0, 90, 180, 270) of a rendered page image."""
    gray = _to_gray(img)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    row_var = float(np.var(bw.mean(axis=1)))
    col_var = float(np.var(bw.mean(axis=0)))

    if row_var >= col_var:
        base_rot = 0
        cand = img
    else:
        base_rot = 90
        cand = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)

    if cand.ndim == 2:
        cand = cv2.cvtColor(cand, cv2.COLOR_GRAY2RGB)

    h, w = cand.shape[:2]
    max_width = 1200
    if w > max_width:
        scale = max_width / w
        cand_det = cv2.resize(
            cand,
            (max_width, max(1, int(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        cand_det = cand

    ocr = _get_angle_classifier_ocr()
    ch, cw = cand_det.shape[:2]
    band = cand_det[int(ch * 0.10) : int(ch * 0.90), int(cw * 0.05) : int(cw * 0.95)]
    dt_boxes, _ = ocr.text_det(band)
    target = band
    if dt_boxes is None or len(dt_boxes) == 0:
        dt_boxes, _ = ocr.text_det(cand_det)
        target = cand_det

    if dt_boxes is None or len(dt_boxes) == 0:
        return base_rot

    crops: list[np.ndarray] = []
    th, tw = target.shape[:2]
    for box in dt_boxes[:24]:
        xs = [int(pt[0]) for pt in box]
        ys = [int(pt[1]) for pt in box]
        x0, x1 = max(0, min(xs)), min(tw, max(xs))
        y0, y1 = max(0, min(ys)), min(th, max(ys))
        if (x1 - x0) >= 12 and (y1 - y0) >= 8 and (x1 - x0) > (y1 - y0):
            crops.append(target[y0:y1, x0:x1])

    if not crops:
        return base_rot

    _, cls_res, _ = ocr.text_cls(crops)
    votes_180 = sum(1 for label, score in cls_res if str(label) == "180" and float(score) > 0.5)
    votes_0 = sum(1 for label, score in cls_res if str(label) == "0" and float(score) > 0.5)
    if votes_180 > votes_0:
        return (base_rot + 180) % 360
    return base_rot


def estimate_skew_angle(img: np.ndarray) -> float:
    """Estimate small page skew angle in degrees within [-45, 45]."""
    gray = _to_gray(img)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 3))
    closed = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, kernel)

    edges = cv2.Canny(closed, 50, 150)
    min_len = max(40, img.shape[1] // 10)
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=60,
        minLineLength=min_len,
        maxLineGap=20,
    )

    angles: list[float] = []
    if lines is not None and len(lines) > 0:
        for line in lines.reshape(-1, 4):
            x1, y1, x2, y2 = line
            dx = float(x2 - x1)
            dy = float(y2 - y1)
            if abs(dx) < 1e-3:
                continue
            deg = float(np.degrees(np.arctan2(dy, dx)))
            if deg > 90.0:
                deg -= 180.0
            elif deg < -90.0:
                deg += 180.0
            if -45.0 <= deg <= 45.0:
                angles.append(deg)

    if angles:
        return float(np.median(angles))

    coords = np.column_stack(np.where(closed > 0))
    if len(coords) < 20:
        return 0.0
    # Convert (row, col) to (x, y) for minAreaRect.
    xy = coords[:, ::-1].astype(np.float32)
    rect_angle = float(cv2.minAreaRect(xy)[-1])
    if rect_angle < -45.0:
        rect_angle += 90.0
    elif rect_angle > 45.0:
        rect_angle -= 90.0
    return rect_angle


def deskew(img: np.ndarray, max_angle: float = 15.0) -> np.ndarray:
    """Deskew a page image, strictly clamping correction to +-max_angle degrees."""
    raw_angle = estimate_skew_angle(img)
    angle = float(np.clip(raw_angle, -max_angle, max_angle))
    if abs(angle) < 0.25:
        return img

    h, w = img.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle, 1.0)
    border_val: int | tuple[int, int, int] = 255 if img.ndim == 2 else (255, 255, 255)
    return cv2.warpAffine(
        img,
        mat,
        (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def denoise(img: np.ndarray) -> np.ndarray:
    """Reduce scan speckle via median blur followed by Gaussian adaptive thresholding."""
    gray = _to_gray(img)
    blurred = cv2.medianBlur(gray, 3)
    return cv2.adaptiveThreshold(
        blurred,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        15,
    )


def crop_borders(img: np.ndarray, margin_px: int = 8) -> np.ndarray:
    """Crop excess whitespace and solid dark scanner borders around page content."""
    gray = _to_gray(img)
    h, w = gray.shape[:2]
    if h < 40 or w < 40:
        return img

    # Mask out solid black scanner strips near the outer 2% edges.
    ink = (gray < 240).astype(np.uint8)
    edge_h = max(2, int(h * 0.02))
    edge_w = max(2, int(w * 0.02))
    dark = gray < 40
    for y in list(range(edge_h)) + list(range(h - edge_h, h)):
        if float(dark[y, :].mean()) > 0.70:
            ink[y, :] = 0
    for x in list(range(edge_w)) + list(range(w - edge_w, w)):
        if float(dark[:, x].mean()) > 0.70:
            ink[:, x] = 0

    ys, xs = np.where(ink > 0)
    if len(xs) == 0 or len(ys) == 0:
        return img

    x0 = max(0, int(xs.min()) - margin_px)
    y0 = max(0, int(ys.min()) - margin_px)
    x1 = min(w, int(xs.max()) + margin_px + 1)
    y1 = min(h, int(ys.max()) + margin_px + 1)

    if ((x1 - x0) * (y1 - y0)) < (0.10 * h * w):
        return img
    return img[y0:y1, x0:x1]


def preprocess_image(img: np.ndarray, declared_rotation: int = 0) -> np.ndarray:
    """Run orientation check (when declared_rotation == 0), border crop, deskew, and denoise."""
    work = img
    if declared_rotation == 0:
        rot = detect_rotation(work)
        if rot != 0:
            work = _rotate_upright(work, rot)

    work = crop_borders(work)
    work = deskew(work)
    return denoise(work)


def prepare(page: pymupdf.Page, dpi: int = 300) -> np.ndarray:
    """Scanned-page chain: render, orientation check, crop, deskew, denoise."""
    img = render(page, dpi=dpi)
    return preprocess_image(img, declared_rotation=int(page.rotation))
