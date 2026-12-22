from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from newsrouter.db import make_engine, make_sessions
from newsrouter.models import Article, ArticleRevision, Source, Story


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = make_engine()
    app.state.sessions = make_sessions(engine)
    yield
    await engine.dispose()


app = FastAPI(title="News Router", version="2", lifespan=lifespan)


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as db:
        yield db


Db = Annotated[AsyncSession, Depends(get_db)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class SourceOut(Out):
    id: int
    title: str
    url: str
    site_url: str | None
    country: str | None
    language: str
    enabled: bool
    poll_seconds: int
    next_poll_at: datetime
    last_success_at: datetime | None
    last_error: str | None
    newest_entry_at: datetime | None
    failures: int


class ArticleOut(Out):
    id: int
    source_id: int
    url: str
    title: str
    summary: str | None
    author: str | None
    image_url: str | None
    published_at: datetime
    updated_at: datetime


class RevisionOut(Out):
    title: str
    summary: str | None
    seen_at: datetime


class ArticleDetail(ArticleOut):
    revisions: list[RevisionOut]


class StoryOut(Out):
    id: int
    title: str
    image_url: str | None
    first_at: datetime
    last_at: datetime
    article_count: int
    source_count: int


class StoryArticle(ArticleOut):
    source_title: str
    country: str | None


class StoryDetail(StoryOut):
    articles: list[StoryArticle]


class ArticlePage(BaseModel):
    items: list[ArticleOut]
    next_before: int | None


class Stats(BaseModel):
    articles: int
    articles_last_hour: int
    articles_ungrouped: int  # English articles not yet put into a story
    stories: int
    revised_articles: int
    sources: int
    sources_failing: int
    sources_stale: int  # still answering, but nothing published for a week
    jobs: dict[str, int]
    oldest_ready_job_seconds: float


@app.get("/api/health")
async def health(db: Db) -> dict[str, str]:
    await db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/stats")
async def stats(db: Db) -> Stats:
    row = (
        await db.execute(
            text("""
                SELECT
                    (SELECT count(*) FROM articles) AS articles,
                    (SELECT count(*) FROM articles
                     WHERE first_seen_at > now() - interval '1 hour') AS articles_last_hour,
                    (SELECT count(*) FROM articles a JOIN sources s ON s.id = a.source_id
                     WHERE a.story_id IS NULL AND s.language = 'en') AS articles_ungrouped,
                    (SELECT count(*) FROM stories) AS stories,
                    (SELECT count(*) FROM articles
                     WHERE updated_at > first_seen_at) AS revised_articles,
                    (SELECT count(*) FROM sources WHERE enabled) AS sources,
                    (SELECT count(*) FROM sources
                     WHERE enabled AND last_error IS NOT NULL) AS sources_failing,
                    (SELECT count(*) FROM sources
                     WHERE enabled AND last_success_at IS NOT NULL
                       AND coalesce(newest_entry_at, '-infinity') < now() - interval '7 days'
                    ) AS sources_stale,
                    (SELECT coalesce(jsonb_object_agg(state, n), '{}') FROM
                     (SELECT state, count(*) AS n FROM jobs GROUP BY state) s) AS jobs,
                    (SELECT coalesce(extract(epoch FROM now() - min(run_at)), 0)::float8 FROM jobs
                     WHERE state = 'queued' AND run_at <= now()) AS oldest_ready_job_seconds
            """)
        )
    ).one()
    return Stats(**row._mapping)


@app.get("/api/sources")
async def list_sources(db: Db) -> list[SourceOut]:
    return [SourceOut.model_validate(s) for s in await db.scalars(select(Source).order_by("title"))]


_story_columns = select(
    Story.id,
    Article.title,
    Article.image_url,
    Story.first_at,
    Story.last_at,
    Story.article_count,
    Story.source_count,
).join(Article, Article.id == Story.lead_article_id)


@app.get("/api/stories")
async def list_stories(
    db: Db,
    hours: Annotated[int, Query(ge=1, le=168, description="Active within this time")] = 24,
    min_sources: Annotated[int, Query(ge=1)] = 2,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[StoryOut]:
    """The most widely covered stories first."""
    rows = await db.execute(
        _story_columns.where(
            Story.last_at > func.now() - func.make_interval(0, 0, 0, 0, hours),
            Story.source_count >= min_sources,
        )
        .order_by(Story.source_count.desc(), Story.last_at.desc(), Story.id)
        .limit(limit)
    )
    return [StoryOut.model_validate(row) for row in rows]


@app.get("/api/stories/{story_id}")
async def get_story(story_id: int, db: Db) -> StoryDetail:
    """A story with its articles, oldest first."""
    story = (await db.execute(_story_columns.where(Story.id == story_id))).one_or_none()
    if story is None:
        raise HTTPException(404, "No such story")
    rows = await db.execute(
        select(Article, Source.title, Source.country)
        .join(Source)
        .where(Article.story_id == story_id)
        .order_by(Article.published_at, Article.id)
    )
    return StoryDetail(
        **StoryOut.model_validate(story).model_dump(),
        articles=[
            StoryArticle(
                **ArticleOut.model_validate(article).model_dump(),
                source_title=title,
                country=country,
            )
            for article, title, country in rows
        ],
    )


@app.get("/api/articles")
async def list_articles(
    db: Db,
    source_id: int | None = None,
    before: Annotated[int | None, Query(description="next_before of the previous page")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ArticlePage:
    order = tuple_(Article.published_at, Article.id)
    query = select(Article).order_by(Article.published_at.desc(), Article.id.desc())
    if source_id is not None:
        query = query.where(Article.source_id == source_id)
    if before is not None:
        last = await db.get(Article, before)
        if last is None:
            raise HTTPException(400, "Unknown cursor")
        query = query.where(order < (last.published_at, last.id))
    rows = list(await db.scalars(query.limit(limit + 1)))
    return ArticlePage(
        items=[ArticleOut.model_validate(a) for a in rows[:limit]],
        next_before=rows[limit - 1].id if len(rows) > limit else None,
    )


@app.get("/api/articles/{article_id}")
async def get_article(article_id: int, db: Db) -> ArticleDetail:
    article = await db.get(Article, article_id)
    if article is None:
        raise HTTPException(404, "No such article")
    revisions = await db.scalars(
        select(ArticleRevision)
        .where(ArticleRevision.article_id == article_id)
        .order_by(ArticleRevision.seen_at, ArticleRevision.id)
    )
    return ArticleDetail(
        **ArticleOut.model_validate(article).model_dump(),
        revisions=[RevisionOut.model_validate(r) for r in revisions],
    )
