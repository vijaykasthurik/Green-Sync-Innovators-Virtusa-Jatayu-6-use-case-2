import time
from collections.abc import Callable
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from src.ingestion.feed import FeedItem, parse_item

_DEFAULT_UA = "GreenSyncComplianceWatcher/0.1 (regulatory-intake)"


class PoliteClient(httpx.Client):
    """httpx.Client carrying per-host crawl delay state."""

    def __init__(self, *args, delay_seconds: float = 2.0, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.delay_seconds = delay_seconds
        self._last_host_call: dict[str, float] = {}

    def throttle_host(
        self,
        url: str,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if self.delay_seconds <= 0:
            return
        host = urlparse(url).netloc.lower()
        now = time.monotonic()
        last = self._last_host_call.get(host)
        if last is not None:
            remaining = self.delay_seconds - (now - last)
            if remaining > 0:
                sleep_fn(remaining)
        self._last_host_call[host] = time.monotonic()


def make_client(
    user_agent: str = _DEFAULT_UA,
    delay_seconds: float = 2.0,
    timeout: float = 20.0,
    transport: httpx.BaseTransport | None = None,
) -> PoliteClient:
    """Create a polite HTTP client with explicit User-Agent and per-host delay."""
    return PoliteClient(
        headers={"User-Agent": user_agent},
        timeout=timeout,
        follow_redirects=True,
        delay_seconds=delay_seconds,
        transport=transport,
    )


def get_with_retry(
    client: httpx.Client,
    url: str,
    max_attempts: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET url with polite host throttling and exponential backoff on 5xx/429/network errors."""
    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        if isinstance(client, PoliteClient):
            client.throttle_host(url, sleep_fn=sleep_fn)
        try:
            resp = client.get(url)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError(
                    f"transient HTTP {resp.status_code}",
                    request=resp.request,
                    response=resp,
                )
            resp.raise_for_status()
            return resp
        except (httpx.HTTPError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < max_attempts:
                sleep_fn(1.0 * (2**attempt))
    assert last_exc is not None
    raise last_exc


def extract_pdf_url_from_html(html: str, page_url: str) -> str | None:
    """Locate the attachment PDF link inside an RBI notification page HTML document."""
    soup = BeautifulSoup(html, "lxml")
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href:
            continue
        lower_href = href.lower()
        link_text = anchor.get_text(" ", strip=True).lower()
        if (
            lower_href.endswith(".pdf")
            or ".pdf?" in lower_href
            or ("pdf" in link_text and "javascript:" not in lower_href)
        ):
            return urljoin(page_url, href)
    return None


def fetch_notification_page(
    client: httpx.Client,
    page_url: str,
    max_attempts: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[bytes, str | None]:
    """Fetch one notification page and return (raw_html_bytes, resolved_pdf_url)."""
    resp = get_with_retry(client, page_url, max_attempts=max_attempts, sleep_fn=sleep_fn)
    pdf_url = extract_pdf_url_from_html(resp.text, page_url)
    return resp.content, pdf_url


def find_pdf_url(
    client: httpx.Client,
    page_url: str,
    max_attempts: int = 3,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str | None:
    """Targeted notification-page fetch returning the attached PDF URL if present."""
    _, pdf_url = fetch_notification_page(
        client,
        page_url,
        max_attempts=max_attempts,
        sleep_fn=sleep_fn,
    )
    return pdf_url


def parse_listing_page(html: str, base_url: str) -> list[FeedItem]:
    """Parse RBI notifications listing HTML page as secondary backfill discovery."""
    soup = BeautifulSoup(html, "lxml")
    items: list[FeedItem] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if "notificationuser.aspx" not in href.lower():
            continue
        title = anchor.get_text(" ", strip=True)
        full_link = urljoin(base_url, href)
        item = parse_item({"title": title, "link": full_link, "description": ""})
        if item is not None:
            items.append(item)
    return items
