import argparse
import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.dialects.postgresql import insert

from newsrouter.catalog import OUTLETS
from newsrouter.config import settings
from newsrouter.db import make_engine
from newsrouter.models import Source


def migrate(url: str | None = None) -> None:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["url"] = url or settings.database_url
    command.upgrade(config, "head")


async def seed(url: str | None = None) -> int:
    """Add the outlet catalog; outlets already present keep their polling state."""
    rows = [
        {"url": o.url, "title": o.title, "country": o.country_code, "language": o.language}
        for o in OUTLETS
    ]
    query = insert(Source).values(rows)
    engine = make_engine(url)
    try:
        async with engine.begin() as db:
            await db.execute(
                query.on_conflict_do_update(
                    index_elements=[Source.url],
                    set_={k: query.excluded[k] for k in ("title", "country", "language")},
                )
            )
    finally:
        await engine.dispose()
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(prog="newsrouter")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or upgrade the database schema")
    commands.add_parser("seed", help="add the built-in outlet catalog")
    commands.add_parser("download-model", help="fetch the language model ahead of time")
    commands.add_parser("worker", help="poll sources and run background jobs")
    serve = commands.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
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
    elif args.command == "worker":
        from newsrouter import worker

        asyncio.run(worker.main())
    elif args.command == "serve":
        import uvicorn

        uvicorn.run("newsrouter.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
