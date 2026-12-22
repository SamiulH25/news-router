import re
from datetime import UTC, datetime
from typing import Annotated, Any
from zoneinfo import available_timezones

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from newsrouter.accounts import auth, feeds
from newsrouter.accounts.auth import ClientAddress, CurrentUser, Token
from newsrouter.accounts.digest import next_digest
from newsrouter.config import settings
from newsrouter.http import Db, Out
from newsrouter.ingest.discover import BadAddress, discover
from newsrouter.ingest.fetch import FetchError
from newsrouter.ingest.parse import NotAFeed
from newsrouter.models import Article, Digest, Follow, Source, Story, Topic, User
from newsrouter.stories.routes import StoryOut, ranked_stories

router = APIRouter(prefix="/api")

MAX_TOPICS = 30
MAX_OPML_BYTES = 1_000_000
_TIMEZONES = available_timezones()

Password = Annotated[str, Field(min_length=10, max_length=200)]


class Login(BaseModel):
    name: Annotated[str, Field(max_length=100)]
    password: Annotated[str, Field(max_length=200)]


class Signup(BaseModel):
    name: str
    password: Password

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,29}", value):
            raise ValueError("Use 3 to 30 letters, digits, - or _")
        return value


class SessionOut(BaseModel):
    token: str


class TopicOut(Out):
    id: int
    name: str
    query: str


class FeedOut(Out):
    id: int
    title: str
    url: str
    shared: bool  # from the catalog, rather than added by someone
    last_success_at: datetime | None
    last_error: str | None


class Me(Out):
    name: str
    digest_hour: int | None
    timezone: str
    ntfy_topic: str | None
    next_digest_at: datetime | None


class Account(Me):
    topics: list[TopicOut]
    feeds: list[FeedOut]


class Preferences(BaseModel):
    digest_hour: Annotated[int, Field(ge=0, le=23)] | None
    timezone: str
    ntfy_topic: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")] | None

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        if value not in _TIMEZONES:
            raise ValueError("Unknown time zone")
        return value


class NewTopic(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    query: Annotated[str, Field(min_length=1, max_length=200)]

    @field_validator("*")
    @classmethod
    def _tidy(cls, value: str) -> str:
        value = " ".join(value.replace("\x00", "").split())
        if not value:
            raise ValueError("Cannot be empty")
        return value


class NewFeed(BaseModel):
    url: str | None = None
    source_id: int | None = None


class ChangePassword(BaseModel):
    current: Annotated[str, Field(max_length=200)]
    new: Password


class Confirm(BaseModel):
    password: Annotated[str, Field(max_length=200)]


class TopicStories(TopicOut):
    stories: list[StoryOut]


class FeedArticle(Out):
    id: int
    title: str
    url: str
    source: str
    published_at: datetime
    story_id: int | None
    source_count: int | None  # outlets with the story


class DigestLink(Out):
    id: int
    created_at: datetime


class DigestOut(DigestLink):
    content: dict[str, Any]


class Page(BaseModel):
    topics: list[TopicStories]
    articles: list[FeedArticle]
    digests: list[DigestLink]


@router.post("/signup", status_code=201)
async def signup(body: Signup, db: Db, address: ClientAddress) -> SessionOut:
    if not settings.signups:
        raise HTTPException(403, "This site is not taking new accounts")
    await auth.count_attempt(db, f"signup:{address}", most=10, minutes=60)
    password_hash = await auth.hash_password(body.password)
    user_id = await db.scalar(
        insert(User)
        .values(name=body.name, password_hash=password_hash)
        .on_conflict_do_nothing(index_elements=[User.name])
        .returning(User.id)
    )
    if user_id is None:
        raise HTTPException(409, "That name is taken")
    token = await auth.start_session(db, user_id)
    await db.commit()
    return SessionOut(token=token)


@router.post("/login")
async def login(body: Login, db: Db, address: ClientAddress) -> SessionOut:
    name = body.name.replace("\x00", "").strip().lower()
    # By address and name, so a stranger cannot lock someone out of their own account.
    await auth.count_attempt(db, f"login:{address}", most=50, minutes=15)
    await auth.count_attempt(db, f"login:{address}:{name}", most=10, minutes=15)
    user = await db.scalar(select(User).where(User.name == name))
    if not await auth.password_matches(user.password_hash if user else None, body.password):
        raise HTTPException(401, "Wrong name or password")
    token = await auth.start_session(db, user.id)
    await db.commit()
    return SessionOut(token=token)


@router.post("/logout", status_code=204)
async def logout(db: Db, token: Token) -> None:
    await auth.end_session(db, token)
    await db.commit()


@router.get("/me")
async def me(user: CurrentUser) -> Me:
    return Me.model_validate(user)


@router.get("/me/account")
async def account(user: CurrentUser, db: Db) -> Account:
    topics = await db.scalars(select(Topic).where(Topic.user_id == user.id).order_by(Topic.id))
    return Account(
        **Me.model_validate(user).model_dump(),
        topics=[TopicOut.model_validate(t) for t in topics],
        feeds=[FeedOut.model_validate(s) for s in await _followed(db, user.id)],
    )


async def _followed(db: Db, user_id: int) -> list[Source]:
    query = select(Source).join(Follow).where(Follow.user_id == user_id)
    return list(await db.scalars(query.order_by(func.lower(Source.title), Source.id)))


@router.put("/me/preferences")
async def set_preferences(body: Preferences, user: CurrentUser, db: Db) -> Me:
    user.digest_hour = body.digest_hour
    user.timezone = body.timezone
    user.ntfy_topic = body.ntfy_topic
    user.next_digest_at = next_digest(body.digest_hour, body.timezone, datetime.now(UTC))
    await db.commit()
    return Me.model_validate(user)


@router.post("/me/password", status_code=204)
async def change_password(body: ChangePassword, user: CurrentUser, token: Token, db: Db) -> None:
    await _check_password(db, user, body.current)
    user.password_hash = await auth.hash_password(body.new)
    await auth.end_other_sessions(db, user.id, token)
    await db.commit()


@router.post("/me/delete", status_code=204)
async def delete_account(body: Confirm, user: CurrentUser, db: Db) -> None:
    await _check_password(db, user, body.password)
    await db.execute(delete(User).where(User.id == user.id))
    await feeds.remove_unfollowed(db)
    await db.commit()


async def _check_password(db: Db, user: User, password: str) -> None:
    await auth.count_attempt(db, f"password:{user.id}", most=10, minutes=15)
    if not await auth.password_matches(user.password_hash, password):
        raise HTTPException(403, "Wrong password")


@router.get("/me/page")
async def page(user: CurrentUser, db: Db) -> Page:
    """Stories for each topic, the latest from followed feeds, and recent digests."""
    topics = []
    for topic in await db.scalars(select(Topic).where(Topic.user_id == user.id).order_by(Topic.id)):
        rows = await db.execute(ranked_stories(hours=72, min_sources=1, limit=6, q=topic.query))
        topics.append(
            TopicStories(
                **TopicOut.model_validate(topic).model_dump(),
                stories=[StoryOut.model_validate(row) for row in rows],
            )
        )
    articles = await db.execute(
        select(
            Article.id,
            Article.title,
            Article.url,
            Source.title.label("source"),
            Article.published_at,
            Article.story_id,
            Story.source_count,
        )
        .join(Source)
        .outerjoin(Story, Story.id == Article.story_id)
        .join(Follow)
        .where(Follow.user_id == user.id)
        .order_by(Article.published_at.desc(), Article.id.desc())
        .limit(40)
    )
    digests = await db.scalars(
        select(Digest).where(Digest.user_id == user.id).order_by(Digest.id.desc()).limit(7)
    )
    return Page(
        topics=topics,
        articles=[FeedArticle.model_validate(row) for row in articles],
        digests=[DigestLink.model_validate(d) for d in digests],
    )


@router.get("/me/digests/{digest_id}")
async def get_digest(digest_id: int, user: CurrentUser, db: Db) -> DigestOut:
    digest = await db.scalar(
        select(Digest).where(Digest.id == digest_id, Digest.user_id == user.id)
    )
    if digest is None:
        raise HTTPException(404, "No such digest")
    return DigestOut.model_validate(digest)


@router.post("/me/topics", status_code=201)
async def add_topic(body: NewTopic, user: CurrentUser, db: Db) -> TopicOut:
    usable = await db.scalar(
        text("SELECT numnode(websearch_to_tsquery('english', :query)) > 0"), {"query": body.query}
    )
    if not usable:
        raise HTTPException(422, "Those words are too common to search for")
    await db.execute(text("SELECT 1 FROM users WHERE id = :id FOR UPDATE"), {"id": user.id})
    count = await db.scalar(select(func.count()).select_from(Topic).where(Topic.user_id == user.id))
    if count >= MAX_TOPICS:
        raise HTTPException(422, f"You can have at most {MAX_TOPICS} topics")
    topic = Topic(user_id=user.id, name=body.name, query=body.query)
    db.add(topic)
    await db.commit()
    return TopicOut.model_validate(topic)


@router.delete("/me/topics/{topic_id}", status_code=204)
async def remove_topic(topic_id: int, user: CurrentUser, db: Db) -> None:
    await db.execute(delete(Topic).where(Topic.id == topic_id, Topic.user_id == user.id))
    await db.commit()


@router.post("/me/feeds", status_code=201)
async def add_feed(body: NewFeed, user: CurrentUser, db: Db, request: Request) -> FeedOut:
    if body.source_id is not None:
        # Only catalog outlets by number, or private feeds could be found by counting.
        source = await db.scalar(select(Source).where(Source.id == body.source_id, Source.shared))
        if source is None:
            raise HTTPException(404, "No such outlet")
        ids = [source.id]
    elif body.url:
        await auth.count_attempt(db, f"feed:{user.id}", most=30, minutes=60)
        try:
            found = await discover(request.app.state.client, body.url)
        except BadAddress as exc:
            raise HTTPException(422, str(exc)) from exc
        except NotAFeed as exc:
            raise HTTPException(422, "No feed was found at that address") from exc
        except FetchError as exc:
            raise HTTPException(422, "That address could not be read") from exc
        ids = await feeds.add_private(db, [found])
    else:
        raise HTTPException(422, "Give an address or an outlet")
    await feeds.follow(db, user.id, ids)
    await db.commit()
    return FeedOut.model_validate(await db.get(Source, ids[0]))


@router.delete("/me/feeds/{source_id}", status_code=204)
async def remove_feed(source_id: int, user: CurrentUser, db: Db) -> None:
    await feeds.unfollow(db, user.id, source_id)
    await db.commit()


class Imported(BaseModel):
    added: int
    already: int


@router.get("/me/opml")
async def export_opml(user: CurrentUser, db: Db) -> Response:
    return Response(
        feeds.write_opml(await _followed(db, user.id)),
        media_type="text/x-opml",
        headers={"Content-Disposition": 'attachment; filename="news-router.opml"'},
    )


@router.post("/me/opml")
async def import_opml(request: Request, user: CurrentUser, db: Db) -> Imported:
    """The feeds are checked when they are first polled, not here."""
    await auth.count_attempt(db, f"opml:{user.id}", most=10, minutes=60)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_OPML_BYTES:
            raise HTTPException(413, "That file is too large")
    found = feeds.read_opml(bytes(body))
    added = await feeds.follow(db, user.id, await feeds.add_private(db, found))
    await db.commit()
    return Imported(added=added, already=len(found) - added)
