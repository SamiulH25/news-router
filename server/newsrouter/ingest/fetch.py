from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from newsrouter.config import settings
from newsrouter.ingest.guard import public_only_transport

USER_AGENT = "NewsRouter/2.0 (RSS reader)"
MAX_RETRY_AFTER_SECONDS = 6 * 3600


class FetchError(Exception):
    def __init__(self, message: str, *, permanent: bool = False, retry_after: float | None = None):
        super().__init__(message)
        self.permanent = permanent
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True)
class Fetched:
    body: bytes | None  # None when the server answered 304 Not Modified
    content_type: str
    url: str
    etag: str | None
    last_modified: str | None


def make_client(
    transport: httpx.AsyncBaseTransport | None = None, *, public_only: bool = True
) -> httpx.AsyncClient:
    if transport is None and public_only:
        transport = public_only_transport()
    return httpx.AsyncClient(
        transport=transport,
        timeout=settings.fetch_timeout_seconds,
        follow_redirects=True,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5",
        },
    )


async def reserve_host(
    db: AsyncSession, url: str, *, interval: float, max_wait: float
) -> float | None:
    """Book the next free request slot for this URL's host.

    Returns the seconds until that slot, or None (nothing booked) if it is over max_wait away.
    The booking is one atomic upsert, so concurrent workers get slots `interval` apart.
    """
    return await db.scalar(
        text("""
            INSERT INTO hosts AS h (host, next_at)
            VALUES (:host, clock_timestamp() + make_interval(secs => :interval))
            ON CONFLICT (host) DO UPDATE SET
                next_at = greatest(h.next_at, clock_timestamp()) + make_interval(secs => :interval)
                WHERE h.next_at <= clock_timestamp() + make_interval(secs => :max_wait)
            RETURNING greatest(0, CAST(extract(
                epoch FROM h.next_at - make_interval(secs => :interval) - clock_timestamp()
            ) AS float8))
        """),
        {
            "host": (urlsplit(url).hostname or "").lower(),
            "interval": interval,
            "max_wait": max_wait,
        },
    )


async def fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    etag: str | None = None,
    last_modified: str | None = None,
) -> Fetched:
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    try:
        async with client.stream("GET", url, headers=headers) as response:
            status = response.status_code
            if status == 304:
                body = None
            elif status != 200:
                raise FetchError(
                    f"HTTP {status}",
                    permanent=400 <= status < 500 and status not in (408, 425, 429),
                    retry_after=_retry_after(response.headers.get("retry-after")),
                )
            else:
                body = await _read_limited(response)
            return Fetched(
                body=body,
                content_type=response.headers.get("content-type", ""),
                url=str(response.url),
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
            )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise FetchError(f"{type(exc).__name__}: {exc}".rstrip(": ")) from exc


async def _read_limited(response: httpx.Response) -> bytes:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > settings.max_feed_bytes:
            raise FetchError(f"Feed is larger than {settings.max_feed_bytes} bytes", permanent=True)
    return bytes(body)


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except ValueError:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = (when - datetime.now(UTC)).total_seconds()
    if not seconds >= 0:  # also rejects NaN
        return None
    return min(seconds, MAX_RETRY_AFTER_SECONDS)
