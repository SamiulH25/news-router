"""Polling one source: fetch, parse, store. Runs as the `poll_source` job."""

import asyncio
import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from newsrouter import queue
from newsrouter.config import settings
from newsrouter.ingest.fetch import FetchError, fetch, reserve_host
from newsrouter.ingest.parse import Entry, NotAFeed, parse_feed
from newsrouter.models import Article, ArticleRevision, Source

logger = logging.getLogger(__name__)

POLL_SOURCE = "poll_source"
MAX_HOST_WAIT_SECONDS = 15.0
MAX_FAILURE_WAIT_SECONDS = 24 * 3600


@dataclass(frozen=True, slots=True)
class Stored:
    new: int
    revised: int


async def schedule_due(db: AsyncSession) -> int:
    """Queue a poll for every source that is due. Safe to run in several workers at once."""
    result = await db.execute(
        text("""
            WITH due AS (
                SELECT id FROM sources WHERE enabled AND next_poll_at <= now()
                AND (shared OR EXISTS (SELECT 1 FROM follows f WHERE f.source_id = sources.id))
                ORDER BY next_poll_at LIMIT 500 FOR UPDATE SKIP LOCKED
            ), moved AS (
                UPDATE sources SET next_poll_at = now() + make_interval(secs => poll_seconds)
                WHERE id IN (SELECT id FROM due) RETURNING id
            )
            INSERT INTO jobs (kind, payload, dedupe_key)
            SELECT :kind, jsonb_build_object('source_id', id), 'poll:' || id FROM moved
            ON CONFLICT (dedupe_key) WHERE state IN ('queued', 'running') DO NOTHING
        """),
        {"kind": POLL_SOURCE},
    )
    return result.rowcount


async def poll_source(
    sessions: async_sessionmaker[AsyncSession], client: httpx.AsyncClient, job: queue.Claimed
) -> None:
    async with sessions.begin() as db:
        source = await db.get(Source, job.payload["source_id"])
        if source is None or not source.enabled:
            await queue.complete(db, job)
            return
        wait = await reserve_host(
            db,
            source.url,
            interval=settings.host_interval_seconds,
            max_wait=MAX_HOST_WAIT_SECONDS,
        )
        if wait is None:
            await queue.snooze(db, job, MAX_HOST_WAIT_SECONDS * random.uniform(0.5, 1))
            return
    await asyncio.sleep(wait)

    now = datetime.now(UTC)
    try:
        fetched = await fetch(
            client, source.url, etag=source.etag, last_modified=source.last_modified
        )
        feed = None
        if fetched.body is not None:
            feed = await asyncio.to_thread(
                parse_feed,
                fetched.body,
                content_type=fetched.content_type,
                url=fetched.url,
                now=now,
                max_age=timedelta(hours=settings.max_article_age_hours),
            )
    except (FetchError, NotAFeed) as exc:
        await _record_failure(sessions, source, job, exc)
        return

    # Storing the articles and finishing the job commit together: if the lease was lost,
    # none of it is kept and the job's new holder does the work.
    async with sessions() as db:
        stored = await store_entries(db, source, feed.entries) if feed else Stored(0, 0)
        poll_seconds = next_interval(source.poll_seconds, found_new=stored.new > 0)
        await db.execute(
            update(Source)
            .where(Source.id == source.id)
            .values(
                etag=fetched.etag if feed else fetched.etag or source.etag,
                last_modified=(
                    fetched.last_modified if feed else fetched.last_modified or source.last_modified
                ),
                site_url=source.site_url or (feed.site_url if feed else None),
                poll_seconds=poll_seconds,
                next_poll_at=func.now() + _seconds(poll_seconds * random.uniform(0.9, 1.1)),
                last_polled_at=func.now(),
                last_success_at=func.now(),
                last_error=None,
                newest_entry_at=feed.newest_at if feed else source.newest_entry_at,
                failures=0,
            )
        )
        if not await queue.complete(db, job):
            logger.warning("Lost the lease on job %s (%s); discarding", job.id, source.title)
            await db.rollback()
            return
        await db.commit()
    logger.info(
        "%s: %s, %s new, %s revised, next poll in %ss",
        source.title,
        f"{feed.total} entries" if feed else "not modified",
        stored.new,
        stored.revised,
        poll_seconds,
    )


async def store_entries(db: AsyncSession, source: Source, entries: list[Entry]) -> Stored:
    """Insert unseen articles; record a revision when the source rewrote one of its own."""
    if not entries:
        return Stored(0, 0)
    # One order for everyone, so two sources carrying the same links cannot deadlock.
    entries = sorted(entries, key=lambda e: e.canonical_url)

    inserted = await db.execute(
        insert(Article)
        .values(
            [
                {
                    "source_id": source.id,
                    "scope": 0 if source.shared else source.id,
                    "url": e.url,
                    "canonical_url": e.canonical_url,
                    "title": e.title,
                    "summary": e.summary,
                    "author": e.author,
                    "image_url": e.image_url,
                    "published_at": e.published_at,
                }
                for e in entries
            ]
        )
        .on_conflict_do_nothing(index_elements=[Article.canonical_url, Article.scope])
        .returning(Article.id, Article.canonical_url)
    )
    new_ids = {url: id_ for id_, url in inserted}
    by_url = {e.canonical_url: e for e in entries}
    revisions = [
        {"article_id": id_, "title": by_url[url].title, "summary": by_url[url].summary}
        for url, id_ in new_ids.items()
    ]

    # Two feeds may carry one link under different headlines. Only the source that brought the
    # article in may revise it, or it would flip back and forth on every poll.
    known = await db.scalars(
        select(Article)
        .where(
            Article.source_id == source.id,
            Article.canonical_url.in_([url for url in by_url if url not in new_ids]),
        )
        .order_by(Article.canonical_url)
        .with_for_update()
    )
    revised = 0
    for article in known:
        entry = by_url[article.canonical_url]
        summary = entry.summary or article.summary
        article.image_url = article.image_url or entry.image_url
        if (entry.title, summary) == (article.title, article.summary):
            continue
        article.title, article.summary = entry.title, summary
        article.updated_at = func.now()
        revisions.append({"article_id": article.id, "title": entry.title, "summary": summary})
        revised += 1

    if revisions:
        await db.execute(insert(ArticleRevision).values(revisions))
    return Stored(new=len(new_ids), revised=revised)


def next_interval(current: int, *, found_new: bool) -> int:
    """Poll busy feeds more often and quiet ones less."""
    wanted = current * (0.7 if found_new else 1.4)
    return round(min(max(wanted, settings.poll_min_seconds), settings.poll_max_seconds))


async def _record_failure(
    sessions: async_sessionmaker[AsyncSession],
    source: Source,
    job: queue.Claimed,
    exc: FetchError | NotAFeed,
) -> None:
    permanent = isinstance(exc, NotAFeed) or exc.permanent
    retry_after = None if permanent else exc.retry_after
    gave_up = permanent or job.attempts >= job.max_attempts
    changes: dict = {"last_polled_at": func.now(), "last_error": str(exc)[:2000]}
    if gave_up:
        failures = source.failures + 1
        wait = min(source.poll_seconds * 2 ** min(failures, 10), MAX_FAILURE_WAIT_SECONDS)
        changes |= {
            "failures": failures,
            "next_poll_at": func.now() + _seconds(max(wait, retry_after or 0)),
        }
    async with sessions() as db:
        await db.execute(update(Source).where(Source.id == source.id).values(**changes))
        if await queue.fail(db, job, str(exc), retry=not permanent, delay=retry_after):
            await db.commit()
        else:
            await db.rollback()
    logger.warning("%s: %s (attempt %s)", source.title, exc, job.attempts)


def _seconds(value: float):
    return func.make_interval(0, 0, 0, 0, 0, 0, value)
