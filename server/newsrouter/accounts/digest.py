"""The daily digest: what happened in someone's topics and feeds, kept on the site and, if they
gave an ntfy topic, announced on their phone."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from newsrouter import queue
from newsrouter.config import settings
from newsrouter.ingest.fetch import make_client
from newsrouter.models import Article, Digest, Follow, Source, Topic, User
from newsrouter.stories.routes import ranked_stories

WRITE_DIGEST = "write_digest"
SEND_DIGEST = "send_digest"
HOURS = 24
STORIES_PER_TOPIC = 5
ARTICLES = 10


def next_digest(hour: int | None, timezone: str, now: datetime) -> datetime | None:
    """The next time it is `hour` o'clock there. Keeps to the clock when it changes."""
    if hour is None:
        return None
    local = now.astimezone(ZoneInfo(timezone))
    day = local.replace(hour=hour, minute=0, second=0, microsecond=0, fold=0)
    while day.astimezone(UTC) <= now:
        day += timedelta(days=1)
    return day.astimezone(UTC)


async def schedule_digests(db: AsyncSession) -> None:
    due = await db.scalars(
        select(User)
        .where(User.next_digest_at <= func.now())
        .order_by(User.next_digest_at)
        .limit(200)
        .with_for_update(skip_locked=True)
    )
    for user in due:
        user.next_digest_at = next_digest(user.digest_hour, user.timezone, datetime.now(UTC))
        await queue.enqueue(db, WRITE_DIGEST, {"user_id": user.id}, dedupe_key=f"digest:{user.id}")


async def write_digest(
    sessions: async_sessionmaker[AsyncSession], _client: httpx.AsyncClient, job: queue.Claimed
) -> None:
    async with sessions() as db:
        user = await db.get(User, job.payload["user_id"])
        if user is not None:
            content = await compose(db, user.id)
            if content["sections"] or content["articles"]:
                digest = Digest(user_id=user.id, content=content)
                db.add(digest)
                await db.flush()
                if user.ntfy_topic:
                    await queue.enqueue(db, SEND_DIGEST, {"digest_id": digest.id})
        # The digest and the end of the job commit together, so a retry cannot write two.
        if not await queue.complete(db, job):
            await db.rollback()
            return
        await db.commit()


async def compose(db: AsyncSession, user_id: int) -> dict[str, Any]:
    topics = await db.scalars(select(Topic).where(Topic.user_id == user_id).order_by(Topic.id))
    wanted = [(topic.name, topic.query, 1) for topic in topics]
    sections, seen = [], set()
    for title, query, outlets in [*wanted, ("Most covered", "", 2)]:
        rows = await db.execute(
            ranked_stories(hours=HOURS, min_sources=outlets, limit=STORIES_PER_TOPIC * 3, q=query)
        )
        fresh = [row for row in rows if row.id not in seen][:STORIES_PER_TOPIC]
        seen.update(row.id for row in fresh)
        if fresh:
            sections.append(
                {
                    "title": title,
                    "stories": [
                        {"id": r.id, "title": r.title, "source_count": r.source_count}
                        for r in fresh
                    ],
                }
            )
    articles = await db.execute(
        select(Article.title, Article.url, Source.title.label("source"))
        .join(Source)
        .join(Follow)
        .where(
            Follow.user_id == user_id,
            Article.published_at > func.now() - timedelta(hours=HOURS),
            Article.story_id.is_(None) | Article.story_id.not_in(seen),
        )
        .order_by(Article.published_at.desc())
        .limit(ARTICLES)
    )
    return {"sections": sections, "articles": [dict(row._mapping) for row in articles]}


async def send_digest(
    sessions: async_sessionmaker[AsyncSession], _client: httpx.AsyncClient, job: queue.Claimed
) -> None:
    async with sessions() as db:
        digest = await db.get(Digest, job.payload["digest_id"])
        user = await db.get(User, digest.user_id) if digest else None
    if digest and user and user.ntfy_topic and digest.sent_at is None:
        headlines = [s["title"] for part in digest.content["sections"] for s in part["stories"]]
        headlines += [article["title"] for article in digest.content["articles"]]
        message = {
            "topic": user.ntfy_topic,
            "title": "Your news digest",
            "message": "\n".join(f"• {title}" for title in headlines[:6])[:3500],
            "click": f"{settings.site_url}/digests/{digest.id}",
        }
        # The operator chose this server, so it may be on a private network.
        async with make_client(public_only=False) as client:
            response = await client.post(
                settings.ntfy_url, content=json.dumps(message), follow_redirects=False
            )
            response.raise_for_status()
    async with sessions.begin() as db:
        if await queue.complete(db, job) and digest:
            stored = await db.get(Digest, digest.id)
            if stored:
                stored.sent_at = func.now()
