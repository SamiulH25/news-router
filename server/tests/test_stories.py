from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pytest
from sqlalchemy import func, select, text

from newsrouter import queue
from newsrouter.api import app
from newsrouter.models import Article, Job, Story
from newsrouter.stories import embedding, jobs
from newsrouter.worker import Worker

NOW = datetime.now(UTC).replace(microsecond=0)


@pytest.fixture(autouse=True)
def fake_model(monkeypatch):
    """Same first word, same meaning."""
    calls = []

    def embed(texts):
        calls.append(len(texts))
        rows = np.full((len(texts), embedding.DIMENSIONS), 0.01, dtype=np.float32)
        for row, value in zip(rows, texts, strict=True):
            row[sum(value.split()[0].encode()) % embedding.DIMENSIONS] = 1
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)

    monkeypatch.setattr(embedding, "embed", embed)
    monkeypatch.setattr(jobs, "DELAY_SECONDS", 0)
    return calls


@pytest.fixture
def add_article(sessions):
    async def add(source_id, title, hours_ago=1.0) -> int:
        async with sessions.begin() as db:
            count = await db.scalar(select(func.count()).select_from(Article))
            link = f"https://news.test/{count}"
            article = Article(
                source_id=source_id,
                url=link,
                canonical_url=link,
                title=title,
                published_at=NOW - timedelta(hours=hours_ago),
            )
            db.add(article)
            await db.flush()
            return article.id

    return add


async def run_grouping(sessions) -> None:
    async with sessions.begin() as db:
        await jobs.schedule_grouping(db)
    await Worker(sessions, None).drain()


async def test_articles_become_stories_and_later_ones_join(sessions, db, add_source, add_article):
    one, two = await add_source("https://a.test"), await add_source("https://b.test")
    await add_article(one, "Volcano erupts near Naples", 5)
    await add_article(two, "Volcano near Naples erupts", 4)
    await add_article(two, "Parliament passes budget", 3)
    await run_grouping(sessions)
    big = await db.scalar(select(Story).where(Story.article_count == 2))
    assert (big.source_count, big.first_at) == (2, NOW - timedelta(hours=5))
    assert await db.scalar(select(func.count()).select_from(Story)) == 2

    late = await add_article(one, "Volcano erupts again near Naples", 1)
    await run_grouping(sessions)
    await db.refresh(big)
    assert (big.article_count, big.source_count) == (3, 2)
    assert big.last_at == NOW - timedelta(hours=1)
    assert (await db.get(Article, late)).story_id == big.id


async def test_work_is_split_into_batches(sessions, db, add_source, add_article, monkeypatch):
    monkeypatch.setattr(jobs, "BATCH", 2)
    source = await add_source()
    for n in range(5):
        await add_article(source, "Volcano erupts near Naples", 5 - n)
    await run_grouping(sessions)
    assert await db.scalar(select(func.count()).where(Job.state == "done")) == 3
    assert (await db.scalar(select(Story))).article_count == 5


async def test_other_languages_wait(sessions, db, add_source, add_article):
    await add_article(await add_source(language="fr"), "Un volcan entre en éruption")
    await run_grouping(sessions)
    assert await db.scalar(select(func.count()).select_from(Job)) == 0


async def test_lost_lease_keeps_embeddings_but_not_stories(
    sessions, db, add_source, add_article, fake_model
):
    await add_article(await add_source(), "Volcano erupts near Naples")
    async with sessions.begin() as tx:
        await jobs.schedule_grouping(tx)
    async with sessions.begin() as tx:
        [job] = await queue.claim(tx, 1, 60)
    async with sessions.begin() as tx:
        await tx.execute(text("UPDATE jobs SET claim = claim + 1"))
    await jobs.group_articles(sessions, None, job)
    assert await db.scalar(select(func.count()).select_from(Story)) == 0
    assert (await db.scalar(select(Article))).embedding is not None

    async with sessions.begin() as tx:
        await tx.execute(text("UPDATE jobs SET state = 'queued'"))
    await run_grouping(sessions)
    assert await db.scalar(select(func.count()).select_from(Story)) == 1
    assert fake_model == [1]


async def test_story_api(sessions, add_source, add_article):
    one, two = await add_source("https://a.test"), await add_source("https://b.test")
    await add_article(one, "Volcano erupts near Naples", 5)
    await add_article(two, "Volcano erupts near Naples", 4)
    await add_article(two, "Parliament passes budget", 3)
    await run_grouping(sessions)
    app.state.sessions = sessions
    transport = httpx.ASGITransport(app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        [story] = (await api.get("/api/stories")).json()
        assert (story["title"], story["source_count"]) == ("Volcano erupts near Naples", 2)
        assert len((await api.get("/api/stories?min_sources=1")).json()) == 2
        assert (await api.get("/api/stories?hours=2&min_sources=1")).json() == []
        detail = (await api.get(f"/api/stories/{story['id']}")).json()
        assert [a["source_title"] for a in detail["articles"]] == [
            "https://a.test",
            "https://b.test",
        ]
        assert [m["source"] for m in detail["coverage"]] == ["https://a.test", "https://b.test"]
        assert detail["articles"][0]["revisions"] == []
        assert (await api.get("/api/stories/999")).status_code == 404

        async def search(q):
            found = await api.get("/api/stories", params={"q": q, "min_sources": 1})
            return [s["title"] for s in found.json()]

        assert await search("erupting volcano") == ["Volcano erupts near Naples"]
        assert await search("volcano\x00 -naples") == []
        assert await search('budget or "near naples"') != []
        assert await search("'\"&|!:*") == []
        assert (await api.get("/api/stats")).json()["articles_ungrouped"] == 0
