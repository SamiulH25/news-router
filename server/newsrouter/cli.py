import argparse
import asyncio
import logging
import secrets
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from newsrouter.catalog import OUTLETS
from newsrouter.config import settings
from newsrouter.db import make_engine
from newsrouter.models import Article, LoginSession, Source, User


def migrate(url: str | None = None) -> None:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["url"] = url or settings.database_url
    command.upgrade(config, "head")


async def seed(url: str | None = None) -> int:
    """Add the outlet catalog; outlets already present keep their polling state."""
    rows = [
        {
            "url": o.url,
            "title": o.title,
            "country": o.country_code,
            "language": o.language,
            "shared": True,
        }
        for o in OUTLETS
    ]
    query = insert(Source).values(rows)
    engine = make_engine(url)
    try:
        async with engine.begin() as db:
            # A feed someone had added privately starts afresh when it joins the catalog.
            private = select(Source.id).where(
                ~Source.shared, Source.url.in_([o.url for o in OUTLETS])
            )
            await db.execute(delete(Article).where(Article.source_id.in_(private)))
            await db.execute(
                query.on_conflict_do_update(
                    index_elements=[Source.url],
                    set_={k: query.excluded[k] for k in ("title", "country", "language", "shared")},
                )
            )
    finally:
        await engine.dispose()
    return len(rows)


async def reset_password(name: str) -> str | None:
    """There is no email to send a link to, so whoever runs the site hands out a new one."""
    from newsrouter.accounts.auth import hash_password

    password = secrets.token_urlsafe(12)
    engine = make_engine()
    try:
        async with engine.begin() as db:
            user_id = await db.scalar(
                update(User)
                .where(User.name == name.lower())
                .values(password_hash=await hash_password(password))
                .returning(User.id)
            )
            await db.execute(delete(LoginSession).where(LoginSession.user_id == user_id))
    finally:
        await engine.dispose()
    return password if user_id else None


def main() -> None:
    parser = argparse.ArgumentParser(prog="newsrouter")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or upgrade the database schema")
    commands.add_parser("seed", help="add the built-in outlet catalog")
    commands.add_parser("download-model", help="fetch the language model ahead of time")
    commands.add_parser("worker", help="poll sources and run background jobs")
    reset = commands.add_parser("reset-password", help="give someone a new random password")
    reset.add_argument("name")
    serve = commands.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--processes", type=int, default=1)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.command == "migrate":
        migrate()
    elif args.command == "seed":
        print(f"{asyncio.run(seed())} outlets in the catalog")
    elif args.command == "download-model":
        from newsrouter.stories import embedding

        embedding.load()
    elif args.command == "reset-password":
        password = asyncio.run(reset_password(args.name))
        print(f"New password: {password}" if password else "No such account")
    elif args.command == "worker":
        from newsrouter import worker

        asyncio.run(worker.main())
    elif args.command == "serve":
        import uvicorn

        uvicorn.run(
            "newsrouter.api:app",
            host=args.host,
            port=args.port,
            workers=args.processes,
            access_log=False,
        )


if __name__ == "__main__":
    main()
