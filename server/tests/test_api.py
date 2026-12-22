from datetime import UTC, datetime, timedelta

import httpx
import pytest

from newsrouter.api import app
from newsrouter.models import Article, ArticleRevision


@pytest.fixture
async def api(sessions):
    app.state.sessions = sessions
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_health_and_empty_stats(api):
    assert (await api.get("/api/health")).json() == {"status": "ok"}
    stats = (await api.get("/api/stats")).json()
    assert stats["articles"] == 0
    assert stats["jobs"] == {}


async def test_stats_flag_a_source_that_stopped_publishing(api, add_source):
    now = datetime.now(UTC)
    old = now - timedelta(days=30)
    await add_source("https://live.test/", last_success_at=now, newest_entry_at=now)
    await add_source("https://dead.test/", last_success_at=now, newest_entry_at=old)
    await add_source("https://empty.test/", last_success_at=now)
    await add_source("https://unpolled.test/")
    assert (await api.get("/api/stats")).json()["sources_stale"] == 2


async def test_articles_page_through_ties_without_gaps(api, sessions, add_source):
    source_id = await add_source()
    now = datetime.now(UTC)
    async with sessions.begin() as db:
        for n in range(7):
            link = f"https://news.test/{n}"
            db.add(
                Article(
                    source_id=source_id,
                    url=link,
                    canonical_url=link,
                    title=f"Headline {n}",
                    published_at=now - timedelta(hours=n // 3),
                )
            )
    seen, before = [], None
    while True:
        params = {"limit": 2} | ({"before": before} if before else {})
        page = (await api.get("/api/articles", params=params)).json()
        seen += [a["title"] for a in page["items"]]
        before = page["next_before"]
        if before is None:
            break
    assert sorted(seen) == [f"Headline {n}" for n in range(7)]
    assert (await api.get("/api/articles", params={"before": 999})).status_code == 400


async def test_article_shows_its_revisions(api, sessions, add_source):
    source_id = await add_source()
    async with sessions.begin() as db:
        article = Article(
            source_id=source_id,
            url="https://news.test/a",
            canonical_url="https://news.test/a",
            title="After",
            published_at=datetime.now(UTC),
        )
        db.add(article)
        await db.flush()
        for title in ("Before", "After"):
            db.add(ArticleRevision(article_id=article.id, title=title))
            await db.flush()
    body = (await api.get(f"/api/articles/{article.id}")).json()
    assert [r["title"] for r in body["revisions"]] == ["Before", "After"]
    assert (await api.get("/api/articles/999")).status_code == 404
