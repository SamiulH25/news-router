import os

import httpx
import pytest
from sqlalchemy import text

from newsrouter.api import app
from newsrouter.cli import migrate
from newsrouter.config import settings
from newsrouter.db import make_engine, make_sessions
from newsrouter.ingest.fetch import make_client
from newsrouter.models import Base, Source


@pytest.fixture(scope="session")
def database_url(tmp_path_factory):
    """TEST_DATABASE_URL if set (its tables are emptied!), else a throwaway bundled Postgres."""
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        migrate(url)
        yield url
        return
    import pixeltable_pgserver

    server = pixeltable_pgserver.get_server(tmp_path_factory.mktemp("pg"))
    url = server.get_uri().replace("postgresql://", "postgresql+psycopg://")
    migrate(url)
    yield url
    server.cleanup()


@pytest.fixture
async def sessions(database_url, monkeypatch):
    monkeypatch.setattr(settings, "host_interval_seconds", 0.0)
    engine = make_engine(database_url)
    async with engine.begin() as db:
        tables = ", ".join(Base.metadata.tables)
        await db.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    app.state.answers.clear()
    yield make_sessions(engine)
    await engine.dispose()


@pytest.fixture
async def db(sessions):
    async with sessions() as session:
        yield session


@pytest.fixture
def add_source(sessions):
    async def add(url="https://news.test/feed", **values) -> int:
        async with sessions.begin() as db:
            source = Source(**{"url": url, "title": url, "shared": True} | values)
            db.add(source)
            await db.flush()
            return source.id

    return add


class FakeWeb:
    """Answers requests from a dict of URL -> httpx.Response, or a callable taking the request."""

    def __init__(self):
        self.pages = {}
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        page = self.pages.get(str(request.url), httpx.Response(404))
        if callable(page):
            return page(request)
        return httpx.Response(page.status_code, headers=page.headers, content=page.content)


@pytest.fixture
async def web():
    fake = FakeWeb()
    async with make_client(httpx.MockTransport(fake)) as client:
        fake.client = client
        yield fake
