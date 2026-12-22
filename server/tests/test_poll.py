import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from sqlalchemy import func, select, text

from newsrouter import queue
from newsrouter.config import settings
from newsrouter.ingest.fetch import FetchError, fetch, reserve_host
from newsrouter.ingest.poll import next_interval, poll_source, schedule_due
from newsrouter.models import Article, ArticleRevision, Job, Source
from newsrouter.worker import Worker

URL = "https://news.test/feed"


def feed(*titles: str, summary="Some summary", links=None) -> bytes:
    items = "".join(
        f"<item><title>{title}</title><link>{link}</link>"
        f"<pubDate>{format_datetime(datetime.now(UTC))}</pubDate>"
        f"<description>{summary}</description></item>"
        for title, link in zip(
            titles, links or [f"https://news.test/{n}" for n in range(len(titles))], strict=True
        )
    )
    return f'<rss version="2.0"><channel><title>T</title>{items}</channel></rss>'.encode()


async def poll(sessions, web) -> int:
    """Poll everything now, whatever its schedule says."""
    async with sessions.begin() as db:
        await db.execute(text("UPDATE sources SET next_poll_at = now()"))
        await schedule_due(db)
    return await Worker(sessions, web.client).drain()


async def test_poll_stores_articles_once(sessions, db, web, add_source):
    await add_source()
    web.pages[URL] = httpx.Response(200, content=feed("First headline", "Second headline"))
    for _ in range(2):
        assert await poll(sessions, web) == 1
    assert await db.scalar(select(func.count()).select_from(Article)) == 2
    assert await db.scalar(select(func.count()).select_from(ArticleRevision)) == 2
    source = await db.scalar(select(Source))
    assert source.last_success_at and source.last_error is None


async def test_rewritten_headline_becomes_a_revision(sessions, db, web, add_source):
    await add_source()
    for title in ("Storm may hit coast", "Storm hits coast", "Storm hits coast"):
        web.pages[URL] = httpx.Response(200, content=feed(title))
        await poll(sessions, web)
    titles = await db.scalars(select(ArticleRevision.title).order_by(ArticleRevision.id))
    assert list(titles) == ["Storm may hit coast", "Storm hits coast"]
    assert (await db.scalar(select(Article))).title == "Storm hits coast"


async def test_only_the_owning_source_revises_an_article(sessions, db, web, add_source):
    await add_source()
    await add_source("https://other.test/feed")
    link = ["https://news.test/shared"]
    web.pages[URL] = httpx.Response(200, content=feed("Headline number one", links=link))
    web.pages["https://other.test/feed"] = httpx.Response(
        200, content=feed("Headline number two", links=link)
    )
    for _ in range(3):
        await poll(sessions, web)
    assert await db.scalar(select(func.count()).select_from(ArticleRevision)) == 1


async def test_sources_sharing_links_do_not_deadlock(sessions, db, web, add_source):
    titles = [f"Headline number {n} here" for n in range(80)]
    links = [f"https://shared.test/{n}" for n in range(80)]
    for n in range(8):
        url = f"https://s{n}.test/feed"
        await add_source(url)
        order = links if n % 2 else links[::-1]
        web.pages[url] = httpx.Response(200, content=feed(*titles, links=order))
    await poll(sessions, web)
    assert await db.scalar(select(func.count()).select_from(Article)) == 80
    assert await db.scalar(select(func.count()).where(Job.state == "done")) == 8


async def test_unchanged_feed_costs_a_304(sessions, db, web, add_source):
    await add_source()

    def page(request):
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=feed("Only headline"), headers={"etag": '"v1"'})

    web.pages[URL] = page
    for _ in range(3):
        await poll(sessions, web)
    assert [r.headers.get("if-none-match") for r in web.requests] == [None, '"v1"', '"v1"']
    source = await db.scalar(select(Source))
    assert source.etag == '"v1"'
    assert source.last_error is None


async def test_missing_feed_is_not_retried_and_backs_off(sessions, db, web, add_source):
    await add_source()
    await poll(sessions, web)
    job = await db.scalar(select(Job))
    source = await db.scalar(select(Source))
    assert (job.state, job.attempts, source.failures) == ("dead", 1, 1)
    assert source.last_error == "HTTP 404"
    assert source.next_poll_at > datetime.now(UTC) + timedelta(seconds=source.poll_seconds * 1.5)


async def test_server_error_is_retried_when_the_server_says(sessions, db, web, add_source):
    await add_source()
    web.pages[URL] = httpx.Response(503, headers={"retry-after": "120"})
    await poll(sessions, web)
    job = await db.scalar(select(Job))
    assert job.state == "queued"
    assert 110 < (job.run_at - datetime.now(UTC)).total_seconds() < 125
    assert (await db.scalar(select(Source))).failures == 0


async def test_nothing_is_stored_when_the_lease_is_lost(sessions, db, web, add_source):
    source_id = await add_source()
    async with sessions.begin() as tx:
        await queue.enqueue(tx, "poll_source", {"source_id": source_id})
    async with sessions.begin() as tx:
        [job] = await queue.claim(tx, 1, 60)
    async with sessions.begin() as tx:
        await tx.execute(text("UPDATE jobs SET claim = claim + 1"))  # someone else has it now
    web.pages[URL] = httpx.Response(200, content=feed("Lost headline"))
    await poll_source(sessions, web.client, job)
    assert await db.scalar(select(func.count()).select_from(Article)) == 0


async def test_scheduling_from_many_workers_queues_each_source_once(sessions, db, add_source):
    for n in range(20):
        await add_source(f"https://s{n}.test/feed")
    await add_source("https://off.test/feed", enabled=False)

    async def schedule():
        async with sessions.begin() as tx:
            await schedule_due(tx)

    await asyncio.gather(*(schedule() for _ in range(8)))
    assert await db.scalar(select(func.count()).select_from(Job)) == 20


async def test_host_slots_are_spaced_and_bounded(sessions):
    async def reserve(url):
        async with sessions.begin() as tx:
            return await reserve_host(tx, url, interval=10, max_wait=25)

    waits = await asyncio.gather(*(reserve(f"https://a.test/{n}") for n in range(5)))
    booked = sorted(w for w in waits if w is not None)
    assert booked == [pytest.approx(n * 10, abs=1) for n in range(3)]
    assert await reserve("https://b.test/") == 0


async def test_busy_host_snoozes_the_job(sessions, db, web, add_source):
    await add_source()
    async with sessions.begin() as tx:
        await tx.execute(
            text("INSERT INTO hosts VALUES ('news.test', now() + interval '1 minute')")
        )
    await poll(sessions, web)
    job = await db.scalar(select(Job))
    assert (job.state, job.attempts, web.requests) == ("queued", 0, [])


async def test_oversized_feed_is_refused(web, monkeypatch):
    monkeypatch.setattr(settings, "max_feed_bytes", 1000)
    web.pages[URL] = httpx.Response(200, content=b"x" * 1001)
    with pytest.raises(FetchError, match="larger than") as error:
        await fetch(web.client, URL)
    assert error.value.permanent


def test_interval_adapts_within_bounds():
    assert next_interval(1000, found_new=True) == 700
    assert next_interval(1000, found_new=False) == 1400
    assert next_interval(300, found_new=True) == settings.poll_min_seconds
    assert next_interval(3600, found_new=False) == settings.poll_max_seconds
