"""Turn feed bytes into clean entries. No I/O, so it can run in a thread."""

import re
from calendar import timegm
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser

from newsrouter.ingest.images import entry_image_url

MAX_ENTRIES = 200

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_AGGREGATOR_TEXT = re.compile(
    r"article\s+url:|comments\s+url:|news\.ycombinator\.com/item", re.IGNORECASE
)
# Section fronts, account pages and rolling live pages rather than single stories.
_JUNK_PATH = re.compile(
    r"/(?:login|signup|register|subscribe|newsletter|account|search|tag|tags|category|topics?|"
    r"authors?|about|contact|privacy|terms|cookie|feed|rss|podcast|videos?|live/[\w-]+)(?:/|$)",
    re.IGNORECASE,
)
_TRACKING_PARAM = re.compile(
    r"^(?:utm_.+|at_.+|fbclid|gclid|igshid|mc_[ce]id|cmp|cmpid|maca|ocid|partner|ref|smid|"
    r"traffic_source|xtor)$",
    re.IGNORECASE,
)


class NotAFeed(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Entry:
    url: str
    canonical_url: str
    title: str
    summary: str | None
    author: str | None
    image_url: str | None
    published_at: datetime


@dataclass(frozen=True, slots=True)
class ParsedFeed:
    title: str | None
    site_url: str | None
    total: int
    # Newest date in the feed, stored or not; tells an abandoned feed from a quiet one.
    newest_at: datetime | None
    entries: list[Entry]


def parse_feed(
    body: bytes, *, content_type: str, url: str, now: datetime, max_age: timedelta
) -> ParsedFeed:
    headers = {"content-type": content_type} if content_type else {}
    parsed = feedparser.parse(body, response_headers=headers)
    if not parsed.version and not parsed.entries:
        raise NotAFeed("Response is not an RSS or Atom feed")

    entries: dict[str, Entry] = {}
    dates = []
    for raw in parsed.entries[:MAX_ENTRIES]:
        published_at = _published(raw, now)
        if published_at is None:
            continue
        dates.append(published_at)
        if published_at < now - max_age:
            continue
        entry = _entry(raw, base_url=url, published_at=published_at)
        if entry:
            entries.setdefault(entry.canonical_url, entry)
    return ParsedFeed(
        title=clean_text(parsed.feed.get("title"))[:200] or None,
        site_url=parsed.feed.get("link"),
        total=len(parsed.entries),
        newest_at=max(dates, default=None),
        entries=list(entries.values()),
    )


def _entry(raw: dict, *, base_url: str, published_at: datetime) -> Entry | None:
    link = raw.get("link")
    if not link:
        return None
    link = urljoin(base_url, link.strip())
    canonical = canonicalize(link)
    if canonical is None or _JUNK_PATH.search(urlsplit(canonical).path):
        return None
    title = clean_text(raw.get("title"))[:1000]
    if sum(c.isalpha() for c in title) < 8 or title.lower().startswith(("http://", "https://")):
        return None
    return Entry(
        url=link,
        canonical_url=canonical,
        title=title,
        summary=_summary(raw.get("summary"), title),
        author=clean_text(raw.get("author"))[:300] or None,
        image_url=entry_image_url(raw, base_url=base_url),
        published_at=published_at,
    )


def canonicalize(url: str) -> str | None:
    """The same article shared through different channels should give the same string."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if port and port not in (80, 443):
        host = f"{host}:{port}"
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _TRACKING_PARAM.match(key)
    ]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, urlencode(sorted(query)), ""))


def clean_text(value: str | None) -> str:
    # Postgres text cannot hold NUL.
    plain = unescape(_TAG.sub(" ", value or "")).replace("\x00", "")
    return _SPACE.sub(" ", plain).strip()


def _summary(raw: str | None, title: str) -> str | None:
    if not raw or _AGGREGATOR_TEXT.search(raw):
        return None
    summary = clean_text(raw)
    if summary.lower() == title.lower() or (summary.startswith("http") and " " not in summary):
        return None
    return summary[:4000] or None


def _published(raw: dict, now: datetime) -> datetime | None:
    """Future dates are pulled back to now.

    Undated entries give None and are skipped: treating them as new let one outlet's frozen
    feed present years-old stories as today's.
    """
    parsed = raw.get("published_parsed") or raw.get("updated_parsed")
    if not parsed:
        return None
    try:
        return min(datetime.fromtimestamp(timegm(parsed), UTC), now)
    except (ValueError, OverflowError, OSError):
        return None
