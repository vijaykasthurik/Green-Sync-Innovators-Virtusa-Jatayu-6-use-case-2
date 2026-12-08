import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlparse

import feedparser
import httpx
from bs4 import BeautifulSoup

FEED_URL = "https://rbi.org.in/notifications_rss.xml"
CIRCULAR_RE = re.compile(r"\bRBI/(?:[A-Z]+/)?\d{4}-(?:\d{4}|\d{2})/\d+\b")
DEPT_RE = re.compile(
    r"\b(DOR|DBR|DNBR|DCBR|FIDD|FMRD|FED|DGBA|DPSS|CSD|IDMD|CO)\b",
)


@dataclass(frozen=True)
class FeedItem:
    """Parsed RBI notification entry from RSS or listing backfill."""

    title: str
    link: str
    description_html: str
    pub_date: datetime | None
    circular_no: str | None
    dept_code: str | None
    notification_id: str | None
    empty_description_quirk: bool = False


def _extract_notification_id(link: str) -> str | None:
    query = parse_qs(urlparse(link).query)
    for key, values in query.items():
        if key.lower() == "id" and values:
            return values[0].strip()
    return None


def _parse_pub_date(raw_date: str | None) -> datetime | None:
    if not raw_date or not raw_date.strip():
        return None
    try:
        dt = parsedate_to_datetime(raw_date.strip())
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _strip_html(html: str) -> str:
    if not html.strip():
        return ""
    return BeautifulSoup(html, "lxml").get_text(" ", strip=True)


def parse_item(
    entry: Mapping[str, object],
    next_entry: Mapping[str, object] | None = None,
) -> FeedItem | None:
    """Parse one RSS entry dict/FeedParserDict into FeedItem, flagging empty-description quirks."""
    title = str(entry.get("title", "") or "").strip()
    link = str(entry.get("link", "") or "").strip()
    if not title or not link:
        return None

    description_html = str(entry.get("description", "") or entry.get("summary", "") or "").strip()
    next_title = str(next_entry.get("title", "") or "").strip() if next_entry else ""
    empty_quirk = (not description_html) or (bool(next_title) and next_title == title)

    plain = f"{title}\n{_strip_html(description_html)}"
    circ_match = CIRCULAR_RE.search(plain)
    circular_no = circ_match.group(0) if circ_match else None

    dept_code: str | None = None
    if circular_no and circular_no.count("/") >= 3:
        dept_code = circular_no.split("/")[1]
    else:
        dept_match = DEPT_RE.search(plain)
        if dept_match:
            dept_code = dept_match.group(1)

    raw_pub = entry.get("published") or entry.get("pubDate")
    pub_date = _parse_pub_date(str(raw_pub) if raw_pub else None)

    return FeedItem(
        title=title,
        link=link,
        description_html=description_html,
        pub_date=pub_date,
        circular_no=circular_no,
        dept_code=dept_code,
        notification_id=_extract_notification_id(link),
        empty_description_quirk=empty_quirk,
    )


def poll_with_raw(
    url: str = FEED_URL,
    client: httpx.Client | None = None,
    xml_bytes: bytes | None = None,
) -> tuple[list[FeedItem], bytes]:
    """Fetch (or read provided) RSS XML and return parsed FeedItems alongside raw XML bytes."""
    if xml_bytes is not None:
        raw = xml_bytes
    elif client is not None:
        resp = client.get(url)
        resp.raise_for_status()
        raw = resp.content
    else:
        with httpx.Client(follow_redirects=True, timeout=20.0) as local_client:
            resp = local_client.get(url)
            resp.raise_for_status()
            raw = resp.content

    parsed = feedparser.parse(raw)
    entries = list(parsed.entries or [])
    items: list[FeedItem] = []
    for idx, entry in enumerate(entries):
        nxt = entries[idx + 1] if idx + 1 < len(entries) else None
        item = parse_item(entry, next_entry=nxt)
        if item is not None:
            items.append(item)
    return items, raw


def poll(
    url: str = FEED_URL,
    client: httpx.Client | None = None,
    xml_bytes: bytes | None = None,
) -> list[FeedItem]:
    """Poll RBI notifications RSS and return parsed FeedItems."""
    items, _ = poll_with_raw(url=url, client=client, xml_bytes=xml_bytes)
    return items
