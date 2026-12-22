from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    MetaData,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {
        datetime: DateTime(timezone=True),
        str: Text,
        dict[str, Any]: JSONB,
    }


class Source(Base):
    """One feed we poll."""

    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    url: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str]
    site_url: Mapped[str | None]
    country: Mapped[str | None]
    language: Mapped[str] = mapped_column(server_default="en")
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    # From the catalog. Feeds people add are private: see newsrouter.accounts.feeds.
    shared: Mapped[bool] = mapped_column(server_default=text("false"))

    # Validators from the last response, sent back so an unchanged feed costs a 304.
    etag: Mapped[str | None]
    last_modified: Mapped[str | None]

    poll_seconds: Mapped[int] = mapped_column(server_default=text("900"))
    next_poll_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_polled_at: Mapped[datetime | None]
    last_success_at: Mapped[datetime | None]
    last_error: Mapped[str | None]
    # Date of the newest entry the feed had when last fetched in full.
    newest_entry_at: Mapped[datetime | None]
    failures: Mapped[int] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index(None, "next_poll_at", postgresql_where=text("enabled")),)


class Story(Base):
    """Articles about one event. The counts and dates summarise its articles."""

    __tablename__ = "stories"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # The member whose headline stands for the story.
    lead_article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="SET NULL", use_alter=True)
    )
    first_at: Mapped[datetime]
    last_at: Mapped[datetime]
    article_count: Mapped[int] = mapped_column(server_default=text("0"))
    source_count: Mapped[int] = mapped_column(server_default=text("0"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index(None, "last_at"),)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    url: Mapped[str]
    # `url` without tracking parameters; what makes an article unique within its scope.
    canonical_url: Mapped[str]
    # 0 for catalog outlets, else the private source's id. Without it a private feed could claim
    # a real article's address first and keep the outlet's own version out.
    scope: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    title: Mapped[str]
    summary: Mapped[str | None]
    author: Mapped[str | None]
    image_url: Mapped[str | None]
    published_at: Mapped[datetime]
    story_id: Mapped[int | None] = mapped_column(ForeignKey("stories.id", ondelete="SET NULL"))
    # 32-bit floats from newsrouter.stories.embedding, over the text as first seen.
    embedding: Mapped[bytes | None]
    first_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        UniqueConstraint("canonical_url", "scope"),
        Index(None, "published_at", "id"),
        Index(None, "source_id", "published_at"),
        Index(None, "story_id"),
        Index(
            "ix_articles_search",
            func.to_tsvector(text("'english'::regconfig"), text("title")),
            postgresql_using="gin",
        ),
    )


class ArticleRevision(Base):
    """What an outlet's headline and summary said, each time either changed.

    The first row is the article as first seen. This cannot be backfilled, so it is recorded
    from the start even though the story timeline that reads it comes later.
    """

    __tablename__ = "article_revisions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    title: Mapped[str]
    summary: Mapped[str | None]
    seen_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index(None, "article_id", "seen_at"),)


class Job(Base):
    """See newsrouter.queue."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    dedupe_key: Mapped[str | None]
    state: Mapped[str] = mapped_column(server_default="queued")  # queued|running|done|dead
    run_at: Mapped[datetime] = mapped_column(server_default=func.now())
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(server_default=text("4"))
    # Bumped on every claim; a worker may only settle the claim it holds.
    claim: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    leased_until: Mapped[datetime | None]
    last_error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]

    __table_args__ = (
        Index("ix_jobs_ready", "run_at", postgresql_where=text("state = 'queued'")),
        Index("ix_jobs_leased", "leased_until", postgresql_where=text("state = 'running'")),
        Index("ix_jobs_finished", "finished_at", postgresql_where=text("finished_at IS NOT NULL")),
        Index(
            "uq_jobs_active_dedupe_key",
            "dedupe_key",
            unique=True,
            postgresql_where=text("state IN ('queued', 'running')"),
        ),
    )


class Host(Base):
    """When each host may next be requested; shared by all workers."""

    __tablename__ = "hosts"

    host: Mapped[str] = mapped_column(primary_key=True)
    next_at: Mapped[datetime]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)  # lower case
    password_hash: Mapped[str]
    digest_hour: Mapped[int | None] = mapped_column(SmallInteger)  # none: no digest
    timezone: Mapped[str] = mapped_column(server_default="UTC")
    ntfy_topic: Mapped[str | None]
    next_digest_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index(None, "next_digest_at"),)


class LoginSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime]

    __table_args__ = (Index(None, "user_id"),)


class Topic(Base):
    """A saved headline search."""

    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str]
    query: Mapped[str]

    __table_args__ = (Index(None, "user_id"),)


class Follow(Base):
    __tablename__ = "follows"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True
    )

    __table_args__ = (Index(None, "source_id"),)


class Digest(Base):
    __tablename__ = "digests"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # As it was when written; see newsrouter.accounts.digest.compose.
    content: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    sent_at: Mapped[datetime | None]

    __table_args__ = (Index(None, "user_id", "id"),)


class Limit(Base):
    """Counts attempts; see newsrouter.accounts.auth.count_attempt."""

    __tablename__ = "limits"

    key: Mapped[str] = mapped_column(primary_key=True)
    count: Mapped[int]
    resets_at: Mapped[datetime]
