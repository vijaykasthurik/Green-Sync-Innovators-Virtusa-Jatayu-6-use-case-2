"""Defensive public HTTPS URL fetcher for A2A document intake.

Enforces:
- https:// scheme only (refuses http:, file:, ftp:, etc.)
- DNS resolution + IP validation on EVERY hop (blocks private, loopback,
  link-local, multicast, reserved, unspecified, and cloud metadata addresses)
- Manual redirect handling (max 3 hops) re-checking scheme and resolved IP
- Hard byte size cap (25 MiB) and time cap (20 s)
- Magic-byte PDF check (%PDF-) — never trusts Content-Type header alone
- HTML landing pages: explicitly extracts and follows the first HTTPS .pdf link
  through the exact same SSRF checks, or refuses cleanly if none is found.
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx

from src.api.page_text import page_as_pdf

MAX_REDIRECTS = 3
MAX_BYTES = 25 * 1024 * 1024  # 25 MiB (matches upload limit)
TIMEOUT_S = 20.0
_PDF_MAGIC = b"%PDF-"
_HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
_META_REFRESH_RE = re.compile(r'url\s*=\s*["\']?([^"\'\s>]+)', re.IGNORECASE)
_GITHUB_BLOB_RE = re.compile(r"^/([^/]+)/([^/]+)/blob/([^/]+/.+\.pdf)$", re.IGNORECASE)


def _rewrite_github_blob_url(url: str) -> str:
    """Turn a GitHub PDF viewer (/blob/) URL into its direct raw.githubusercontent.com URL."""
    parsed = urlparse(url)
    if (
        parsed.scheme.lower() != "https"
        or (parsed.hostname or "").lower() != "github.com"
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
    ):
        return url
    match = _GITHUB_BLOB_RE.match(parsed.path)
    if not match:
        return url
    owner, repo, rest = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{rest}"


class UrlFetchError(ValueError):
    """Raised when a supplied URL is unsafe, unreachable, or not a valid PDF."""


@dataclass(frozen=True)
class FetchedPdf:
    data: bytes
    filename: str
    final_url: str
    source_page_url: str | None = None
    redirects: int = 0
    from_page_text: bool = False  # the PDF was made from the text of a web page


def _validate_public_ip(raw_ip: str) -> None:
    addr = ipaddress.ip_address(raw_ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    ):
        raise UrlFetchError(f"Refused non-public destination address: {addr}")


def _validate_https_url(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise UrlFetchError(f"Only https:// URLs are allowed (got {parsed.scheme!r}).")
    if not parsed.hostname:
        raise UrlFetchError("URL must include a hostname.")
    if parsed.username or parsed.password:
        raise UrlFetchError("URLs with embedded credentials are not allowed.")
    host = parsed.hostname.strip().lower()
    if host in ("localhost", "metadata.google.internal", "metadata"):
        raise UrlFetchError(f"Refused non-public host: {host}")
    port = parsed.port or 443
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UrlFetchError(f"Could not resolve host {host!r}: {exc}") from exc
    if not infos:
        raise UrlFetchError(f"Host {host!r} did not resolve to any IP address.")
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            _validate_public_ip(str(sockaddr[0]))
    return host, port


def _extract_pdf_links(html_text: str, base_url: str) -> list[str]:
    raw_links = _HREF_RE.findall(html_text) + _META_REFRESH_RE.findall(html_text)
    found: list[str] = []
    seen: set[str] = set()
    for raw in raw_links:
        cleaned = html.unescape(raw).strip()
        if not cleaned or cleaned.startswith(("javascript:", "mailto:", "#")):
            continue
        candidate = urljoin(base_url, cleaned)
        parsed = urlparse(candidate)
        if parsed.scheme.lower() != "https":
            continue
        if ".pdf" not in parsed.path.lower() and ".pdf" not in parsed.query.lower():
            continue
        if candidate not in seen:
            seen.add(candidate)
            found.append(candidate)
    # Prefer direct document hosts (e.g. rbidocs / uploads / pdfs paths)
    found.sort(key=lambda u: (0 if "/pdfs/" in u.lower() or "docs." in u.lower() else 1, u))
    return found


def _guess_filename(url: str) -> str:
    parsed = urlparse(url)
    leaf = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if leaf.lower().endswith(".pdf") and re.match(r"^[A-Za-z0-9._-]+$", leaf):
        if len(leaf) > 120:
            return leaf[:116] + ".pdf"
        return leaf
    return "fetched_circular.pdf"


def _download_checked(
    url: str,
    *,
    max_bytes: int = MAX_BYTES,
    timeout_s: float = TIMEOUT_S,
    max_redirects: int = MAX_REDIRECTS,
    client: httpx.Client | None = None,
) -> tuple[bytes, str, str, int]:
    deadline = time.monotonic() + timeout_s
    current = url
    redirects = 0
    headers = {
        "User-Agent": "CircularComplianceA2A/1.0 (PDF intake)",
        "Accept": "application/pdf, text/html;q=0.8",
    }
    own_client = client is None
    sess = client or httpx.Client(follow_redirects=False, timeout=timeout_s)
    try:
        while True:
            _validate_https_url(current)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise UrlFetchError(f"URL fetch exceeded {timeout_s:.0f}s time limit.")
            try:
                with sess.stream("GET", current, headers=headers, timeout=remaining) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        loc = resp.headers.get("location")
                        if not loc:
                            raise UrlFetchError("Redirect response missing Location header.")
                        redirects += 1
                        if redirects > max_redirects:
                            raise UrlFetchError(f"Too many redirects (max {max_redirects}).")
                        current = urljoin(current, loc)
                        continue
                    if resp.status_code != 200:
                        raise UrlFetchError(f"Upstream returned HTTP {resp.status_code}.")
                    cl = resp.headers.get("content-length")
                    if cl and cl.isdigit() and int(cl) > max_bytes:
                        raise UrlFetchError(f"File exceeds {max_bytes // (1024 * 1024)} MiB limit.")
                    buf = bytearray()
                    for chunk in resp.iter_bytes():
                        if time.monotonic() > deadline:
                            raise UrlFetchError(f"URL fetch exceeded {timeout_s:.0f}s time limit.")
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise UrlFetchError(
                                f"File exceeds {max_bytes // (1024 * 1024)} MiB limit."
                            )
                    ctype = resp.headers.get("content-type", "")
                    return bytes(buf), current, ctype, redirects
            except httpx.HTTPError as exc:
                raise UrlFetchError(f"Network error fetching URL: {type(exc).__name__}") from exc
    finally:
        if own_client:
            sess.close()


def fetch_public_pdf(
    url: str,
    *,
    max_bytes: int = MAX_BYTES,
    timeout_s: float = TIMEOUT_S,
    max_redirects: int = MAX_REDIRECTS,
    client: httpx.Client | None = None,
    allow_page_text: bool = False,
) -> FetchedPdf:
    """Fetch a PDF from a public HTTPS URL (following one HTML->PDF link hop if needed)."""
    url = _rewrite_github_blob_url(url.strip())
    data, final_url, ctype, redirects = _download_checked(
        url,
        max_bytes=max_bytes,
        timeout_s=timeout_s,
        max_redirects=max_redirects,
        client=client,
    )
    if data[:5] == _PDF_MAGIC:
        return FetchedPdf(
            data=data,
            filename=_guess_filename(final_url),
            final_url=final_url,
            source_page_url=None,
            redirects=redirects,
        )

    # Explicit HTML landing-page handling: follow a single verified HTTPS PDF link.
    snippet = data[:2048].lstrip().lower()
    is_html = "text/html" in ctype.lower() or snippet.startswith((b"<!doctype html", b"<html"))
    if is_html:
        html_text = data.decode("utf-8", errors="replace")
        pdf_links = _extract_pdf_links(html_text, final_url)
        problem = "URL returned an HTML page containing no linked https:// PDF document."
        if pdf_links:
            problem = (
                "Followed PDF link from HTML page, but the downloaded bytes are not a valid PDF."
            )
            try:
                pdf_data, pdf_final, _, pdf_redirects = _download_checked(
                    pdf_links[0],
                    max_bytes=max_bytes,
                    timeout_s=timeout_s,
                    max_redirects=max_redirects,
                    client=client,
                )
            except UrlFetchError as exc:
                if not allow_page_text:
                    raise
                problem = str(exc)
            else:
                if pdf_data[:5] == _PDF_MAGIC:
                    return FetchedPdf(
                        data=pdf_data,
                        filename=_guess_filename(pdf_final),
                        final_url=pdf_final,
                        source_page_url=final_url,
                        redirects=redirects + pdf_redirects,
                    )
        if allow_page_text:
            made = page_as_pdf(html_text, final_url)
            if made is not None:
                return FetchedPdf(
                    data=made,
                    filename="web_page_text.pdf",
                    final_url=final_url,
                    source_page_url=final_url,
                    redirects=redirects,
                    from_page_text=True,
                )
        raise UrlFetchError(
            f"{problem} The website may block automated downloads. Open the link in a browser, "
            "save the PDF, and send it as a base64 file part."
        )

    raise UrlFetchError("Downloaded content is not a valid PDF (missing %PDF- header).")
