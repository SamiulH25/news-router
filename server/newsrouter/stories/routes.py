from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, TypeAdapter
from sqlalchemy import Select, func, select, text
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from newsrouter.http import ArticleOut, Out, RevisionOut
from newsrouter.models import Article, ArticleRevision, Source, Story
from newsrouter.stories.compare import compare_headlines

router = APIRouter(prefix="/api/stories")

HALF_LIFE_HOURS = 12
_ENGLISH = text("'english'::regconfig")


class Mention(BaseModel):
    source: str
    at: datetime


class StoryOut(Out):
    id: int
    title: str
    summary: str | None
    image_url: str | None
    lead_source: str
    first_at: datetime
    last_at: datetime
    article_count: int
    source_count: int
    coverage: list[Mention]  # every article, oldest first


class PieceOut(Out):
    text: str
    unique: bool  # no other outlet uses these words


class StoryArticle(ArticleOut):
    source_title: str
    country: str | None
    headline: list[PieceOut]
    revisions: list[RevisionOut]  # empty unless the outlet rewrote it


class StoryDetail(StoryOut):
    articles: list[StoryArticle]


_stories_json = TypeAdapter(list[StoryOut])

_coverage = (
    select(
        func.jsonb_agg(
            aggregate_order_by(
                func.jsonb_build_object("source", Source.title, "at", Article.published_at),
                Article.published_at,
            )
        )
    )
    .select_from(Article)
    .join(Source)
    .where(Article.story_id == Story.id)
    .correlate(Story)
    .scalar_subquery()
)
_lead = aliased(Article)
_lead_source = aliased(Source)
_stories = (
    select(
        Story.id,
        _lead.title,
        _lead.summary,
        _lead.image_url,
        _lead_source.title.label("lead_source"),
        Story.first_at,
        Story.last_at,
        Story.article_count,
        Story.source_count,
        _coverage.label("coverage"),
    )
    .join(_lead, _lead.id == Story.lead_article_id)
    .join(_lead_source, _lead_source.id == _lead.source_id)
)


def stories_matching(query: str) -> Select[tuple[int]]:
    """Ids of stories with a headline matching a web-style query: words, "phrases", or, -not."""
    query = query.replace("\x00", " ")  # Postgres refuses it
    return select(Article.story_id).where(
        Article.story_id.is_not(None),
        func.to_tsvector(_ENGLISH, Article.title).op("@@")(
            func.websearch_to_tsquery(_ENGLISH, query)
        ),
    )


def ranked_stories(*, hours: int, min_sources: int, limit: int, q: str = "") -> Select:
    """Widely covered and recent stories first."""
    age = func.extract("epoch", func.now() - Story.last_at) / 3600
    score = Story.source_count * func.power(0.5, age / HALF_LIFE_HOURS)
    query = _stories.where(
        Story.last_at > func.now() - func.make_interval(0, 0, 0, 0, hours),
        Story.source_count >= min_sources,
    )
    if q.strip():
        query = query.where(Story.id.in_(stories_matching(q)))
    return query.order_by(score.desc(), Story.id).limit(limit)


async def _cached(request: Request, make: Callable[[AsyncSession], Awaitable[bytes]]) -> Response:
    async def with_own_session() -> bytes:
        # Not the request's session: that closes if this visitor leaves while others wait.
        async with request.app.state.sessions() as db:
            return await make(db)

    key = f"{request.url.path}?{sorted(request.query_params.multi_items())}"
    body = await request.app.state.answers.get(key, with_own_session)
    return Response(body, media_type="application/json")


@router.get("", response_model=list[StoryOut])
async def list_stories(
    request: Request,
    q: Annotated[str, Query(max_length=200, description="Words any headline must match")] = "",
    hours: Annotated[int, Query(ge=1, le=720, description="Active within this time")] = 24,
    min_sources: Annotated[int, Query(ge=1, le=1000)] = 2,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Response:
    async def make(db: AsyncSession) -> bytes:
        query = ranked_stories(hours=hours, min_sources=min_sources, limit=limit, q=q)
        return _stories_json.dump_json(
            [StoryOut.model_validate(row) for row in await db.execute(query)]
        )

    return await _cached(request, make)


@router.get("/{story_id}", response_model=StoryDetail)
async def get_story(story_id: int, request: Request) -> Response:
    """A story with its articles, oldest first."""

    async def make(db: AsyncSession) -> bytes:
        return (await story_detail(db, story_id)).model_dump_json().encode()

    return await _cached(request, make)


async def story_detail(db: AsyncSession, story_id: int) -> StoryDetail:
    story = (await db.execute(_stories.where(Story.id == story_id))).one_or_none()
    if story is None:
        raise HTTPException(404, "No such story")
    rows = (
        await db.execute(
            select(Article, Source.title, Source.country)
            .join(Source)
            .where(Article.story_id == story_id)
            .order_by(Article.published_at, Article.id)
        )
    ).all()
    history: dict[int, list[RevisionOut]] = {article.id: [] for article, _, _ in rows}
    for revision in await db.scalars(
        select(ArticleRevision)
        .where(ArticleRevision.article_id.in_(history))
        .order_by(ArticleRevision.seen_at, ArticleRevision.id)
    ):
        history[revision.article_id].append(RevisionOut.model_validate(revision))
    headlines = compare_headlines([(a.source_id, a.title, a.summary) for a, _, _ in rows])
    return StoryDetail(
        **StoryOut.model_validate(story).model_dump(),
        articles=[
            StoryArticle(
                **ArticleOut.model_validate(article).model_dump(),
                source_title=title,
                country=country,
                headline=[PieceOut.model_validate(piece) for piece in headline],
                revisions=history[article.id] if len(history[article.id]) > 1 else [],
            )
            for (article, title, country), headline in zip(rows, headlines, strict=True)
        ],
    )
