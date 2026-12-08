import hashlib
import logging

from src.contracts.errors import DocIntelError

logger = logging.getLogger(__name__)


def sha256(body: bytes) -> str:
    """Return lowercase hex SHA-256 digest of raw bytes."""
    return hashlib.sha256(body).hexdigest()


def applied_validation_gates(*, has_http_content_type: bool) -> list[str]:
    """Return the exact intake gate names executed for HTTP vs local manual ingestion."""
    if has_http_content_type:
        return [
            "magic_bytes(%PDF)",
            "min_bytes(>=2048)",
            "content_type_logged",
            "sha256_unique",
        ]
    return [
        "magic_bytes(%PDF)",
        "min_bytes(>=2048)",
        "sha256_unique",
    ]


def validate_pdf(
    body: bytes,
    content_type: str | None = None,
    min_bytes: int = 2048,
) -> None:
    """Validate PDF bytes in strict cheapest-first order; never trust Content-Type."""
    # Gate 1: magic bytes first (catches HTML WAF/CAPTCHA/404 pages immediately).
    if not body.startswith(b"%PDF"):
        raise DocIntelError(
            "validate",
            f"payload does not begin with %PDF magic bytes (content_type={content_type!r})",
        )

    # Gate 2: minimum realistic PDF payload size.
    if len(body) < min_bytes:
        raise DocIntelError(
            "validate",
            f"PDF payload too small ({len(body)} bytes < {min_bytes} bytes)",
        )

    # Gate 3 (HTTP fetches only): log Content-Type for audit visibility, never fail or trust on it.
    if content_type is None:
        logger.info(
            "PDF passed magic-byte & size validation (local file, size=%d; no HTTP Content-Type)",
            len(body),
        )
    elif "pdf" not in content_type.lower():
        logger.warning("PDF passed magic-byte validation despite content_type=%r", content_type)
    else:
        logger.info("PDF passed validation (size=%d, content_type=%r)", len(body), content_type)
