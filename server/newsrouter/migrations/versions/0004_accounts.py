"""accounts"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table(
        "limits",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("resets_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_limits")),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("digest_hour", sa.SmallInteger(), nullable=True),
        sa.Column("timezone", sa.Text(), server_default="UTC", nullable=False),
        sa.Column("ntfy_topic", sa.Text(), nullable=True),
        sa.Column("next_digest_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("name", name=op.f("uq_users_name")),
    )
    op.create_index(op.f("ix_users_next_digest_at"), "users", ["next_digest_at"], unique=False)
    op.create_table(
        "digests",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_digests_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_digests")),
    )
    op.create_index(op.f("ix_digests_user_id_id"), "digests", ["user_id", "id"], unique=False)
    op.create_table(
        "follows",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f("fk_follows_source_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_follows_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "source_id", name=op.f("pk_follows")),
    )
    op.create_index(op.f("ix_follows_source_id"), "follows", ["source_id"], unique=False)
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_sessions")),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)
    op.create_table(
        "topics",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_topics_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_topics")),
    )
    op.create_index(op.f("ix_topics_user_id"), "topics", ["user_id"], unique=False)
    op.add_column(
        "articles", sa.Column("scope", sa.BigInteger(), server_default=sa.text("0"), nullable=False)
    )
    op.drop_index(op.f("ix_articles_source_id"), table_name="articles")
    op.drop_constraint(op.f("uq_articles_canonical_url"), "articles", type_="unique")
    op.create_index(
        op.f("ix_articles_source_id_published_at"),
        "articles",
        ["source_id", "published_at"],
        unique=False,
    )
    op.create_unique_constraint(
        op.f("uq_articles_canonical_url_scope"), "articles", ["canonical_url", "scope"]
    )
    op.add_column(
        "sources",
        sa.Column("shared", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    # Until now every source came from the catalog.
    op.execute("UPDATE sources SET shared = true")


def downgrade() -> None:
    op.drop_column("sources", "shared")
    op.drop_constraint(op.f("uq_articles_canonical_url_scope"), "articles", type_="unique")
    op.drop_index(op.f("ix_articles_source_id_published_at"), table_name="articles")
    op.create_unique_constraint(
        op.f("uq_articles_canonical_url"),
        "articles",
        ["canonical_url"],
        postgresql_nulls_not_distinct=False,
    )
    op.create_index(op.f("ix_articles_source_id"), "articles", ["source_id"], unique=False)
    op.drop_column("articles", "scope")
    op.drop_index(op.f("ix_topics_user_id"), table_name="topics")
    op.drop_table("topics")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_index(op.f("ix_follows_source_id"), table_name="follows")
    op.drop_table("follows")
    op.drop_index(op.f("ix_digests_user_id_id"), table_name="digests")
    op.drop_table("digests")
    op.drop_index(op.f("ix_users_next_digest_at"), table_name="users")
    op.drop_table("users")
    op.drop_table("limits")
