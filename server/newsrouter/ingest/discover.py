"""Finds the feed behind an address a person typed: the feed itself, or a page that names one."""

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from newsrouter.ingest.fetch import Fetched, FetchError, fetch
from newsrouter.ingest.parse import NotAFeed, ParsedFeed, parse_feed

_FEED_TYPES = {"application/rss+xml", "application/atom+xml"}
MAX_URL = 2000


class BadAddress(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Found:
    url: str
    title: str
    site_url: str | None


def clean_address(value: str) -> str:
    value = value.strip()
    if "://" not in value:
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        host, port = parts.hostname, parts.port
    except ValueError as exc:
        raise BadAddress("That is not a web address") from exc
    if parts.scheme not in ("http", "https") or not host or "." not in host or len(value) > MAX_URL:
        raise BadAddress("That is not a web address")
    if any(c.isspace() or not c.isprintable() for c in value):
        raise BadAddress("That is not a web address")
    if parts.username or parts.password:
        raise BadAddress("Addresses with a password in them are not supported")
    netloc = host.lower() if port is None else f"{host.lower()}:{port}"
    return parts._replace(netloc=netloc, path=parts.path or "/", fragment="").geturl()


async def discover(client: httpx.AsyncClient, address: str) -> Found:
    """Raises BadAddress, FetchError or NotAFeed."""
    url = clean_address(address)
    fetched = await fetch(client, url)
    try:
        return _found(url, await _parse(fetched))
    except NotAFeed:
        link = _FeedLink.find((fetched.body or b"").decode("utf-8", "replace"))
        if link is None:
            raise
    url = clean_address(urljoin(fetched.url, link))
    return _found(url, await _parse(await fetch(client, url)))


async def _parse(fetched: Fetched) -> ParsedFeed:
    if fetched.body is None:
        raise FetchError("The site sent nothing")
    return await asyncio.to_thread(
        parse_feed,
        fetched.body,
        content_type=fetched.content_type,
        url=fetched.url,
        now=datetime.now(UTC),
        max_age=timedelta(0),
    )


def _found(url: str, feed: ParsedFeed) -> Found:
    return Found(url, feed.title or urlsplit(url).hostname or url, feed.site_url)


class _FeedLink(HTMLParser):
    href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "link" or self.href:
            return
        values = {name: value or "" for name, value in attrs}
        if (
            "alternate" in values.get("rel", "").lower().split()
            and values.get("type", "").lower().strip() in _FEED_TYPES
        ):
            self.href = values.get("href", "").strip() or None

    @classmethod
    def find(cls, html: str) -> str | None:
        parser = cls()
        parser.feed(html[:500_000])
        return parser.href
