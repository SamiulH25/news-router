"""The `group_articles` job: puts newly collected articles into stories."""

import asyncio
import logging
from datetime import timedelta

import httpx
import numpy as np
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from newsrouter import live, queue
from newsrouter.models import Article, Source, Story
from newsrouter.stories import embedding
from newsrouter.stories.grouping import (
    UNGROUPED,
    WINDOW_HOURS,
    Doc,
    embedding_text,
    group,
    most_central,
)

logger = logging.getLogger(__name__)

GROUP_ARTICLES = "group_articles"
# Enough to keep up, few enough to embed well within the job timeout.
BATCH = 64
# Lets a burst of polls land first, so related articles are judged together.
DELAY_SECONDS = 10
_LOCK = 7_301_001  # any constant; keeps two grouping transactions apart

# The embedding model only knows English.
_waiting = (
    select(Article.id)
    .join(Source)
    .where(Article.story_id.is_(None), Source.language == "en", Source.shared)
    .order_by(Article.published_at, Article.id)
)


async def schedule_grouping(db: AsyncSession) -> None:
    if await db.scalar(_waiting.limit(1)):
        await queue.enqueue(db, GROUP_ARTICLES, dedupe_key=GROUP_ARTICLES, delay=DELAY_SECONDS)


async def group_articles(
    sessions: async_sessionmaker[AsyncSession], _client: httpx.AsyncClient, job: queue.Claimed
) -> None:
    await _embed_waiting(sessions)
    async with sessions() as db:
        # The queue already runs one of these at a time, except when a lease runs out early.
        await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK})
        grouped, created = await _group_embedded(db)
        more = await db.scalar(_waiting.limit(1)) is not None
        if not await queue.complete(db, job):
            await db.rollback()
            return
        if more:
            await queue.enqueue(db, GROUP_ARTICLES, dedupe_key=GROUP_ARTICLES)
        if grouped:
            await live.announce(db, grouped)  # delivered when this commits
        await db.commit()
    logger.info("Grouped %s articles, %s new stories", grouped, created)


async def _embed_waiting(sessions: async_sessionmaker[AsyncSession]) -> None:
    async with sessions() as db:
        rows = (
            await db.execute(
                select(Article.id, Article.title, Article.summary).where(
                    Article.id.in_(_waiting.limit(BATCH)), Article.embedding.is_(None)
                )
            )
        ).all()
    if not rows:
        return
    vectors = await asyncio.to_thread(
        embedding.embed, [embedding_text(row.title, row.summary) for row in rows]
    )
    # Saved on their own: if grouping fails, the slow part is not repeated.
    async with sessions.begin() as db:
        await db.execute(
            update(Article),
            [
                {"id": row.id, "embedding": vector.tobytes()}
                for row, vector in zip(rows, vectors, strict=True)
            ],
        )


async def _group_embedded(db: AsyncSession) -> tuple[int, int]:
    columns = (
        Article.id,
        Article.title,
        Article.summary,
        Article.published_at,
        Article.story_id,
        Article.embedding,
    )
    batch = (
        await db.execute(
            select(*columns)
            .where(Article.id.in_(_waiting.limit(BATCH)), Article.embedding.is_not(None))
            .order_by(Article.published_at, Article.id)
        )
    ).all()
    if not batch:
        return 0, 0
    window = timedelta(hours=WINDOW_HOURS)
    placed = (
        await db.execute(
            select(*columns).where(
                Article.story_id.is_not(None),
                Article.published_at.between(
                    batch[0].published_at - window, batch[-1].published_at + window
                ),
            )
        )
    ).all()
    rows = [*placed, *batch]
    vectors = np.frombuffer(b"".join(row.embedding for row in rows), dtype=np.float32)
    vectors = vectors.reshape(len(rows), embedding.DIMENSIONS)
    docs = [
        Doc(
            title=row.title,
            summary=row.summary,
            hours=row.published_at.timestamp() / 3600,
            story=UNGROUPED if row.story_id is None else row.story_id,
        )
        for row in rows
    ]
    stories = await asyncio.to_thread(group, docs, vectors)

    known = {row.story_id for row in placed}
    members: dict[int, list[int]] = {}
    for index, story in enumerate(stories.tolist()):
        members.setdefault(story, []).append(index)
    touched = {int(story) for story in stories[len(placed) :]}

    # group() numbers new stories itself; swap those numbers for real ids.
    new = sorted(touched - known)
    ids = {story: story for story in known}
    if new:
        blank = {"first_at": func.now(), "last_at": func.now()}
        created = await db.scalars(insert(Story).values([blank] * len(new)).returning(Story.id))
        ids |= dict(zip(new, created, strict=True))
    await db.execute(
        update(Article),
        [
            {"id": row.id, "story_id": ids[story]}
            for row, story in zip(batch, stories[len(placed) :].tolist(), strict=True)
        ],
    )
    await db.execute(
        update(Story),
        [
            {
                "id": ids[story],
                "lead_article_id": rows[members[story][most_central(vectors[members[story]])]].id,
            }
            for story in sorted(touched)
        ],
    )
    await db.execute(
        text("""
            UPDATE stories s SET first_at = a.first_at, last_at = a.last_at,
                article_count = a.articles, source_count = a.sources, updated_at = now()
            FROM (
                SELECT story_id, min(published_at) AS first_at, max(published_at) AS last_at,
                       count(*) AS articles, count(DISTINCT source_id) AS sources
                FROM articles WHERE story_id = ANY(:ids) GROUP BY story_id
            ) a WHERE s.id = a.story_id
        """),
        {"ids": [ids[story] for story in touched]},
    )
    return len(batch), len(new)
