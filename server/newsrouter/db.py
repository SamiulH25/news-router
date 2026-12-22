from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from newsrouter.config import settings


def make_engine(url: str | None = None) -> AsyncEngine:
    return create_async_engine(
        url or settings.database_url,
        pool_size=settings.worker_concurrency + 4,
        pool_pre_ping=True,
    )


def make_sessions(engine: AsyncEngine) -> async_sessionmaker:
    return async_sessionmaker(engine, expire_on_commit=False)
