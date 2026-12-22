import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, text, update

from newsrouter.accounts import digest as digests
from newsrouter.accounts.digest import next_digest, schedule_digests
from newsrouter.api import app
from newsrouter.config import settings
from newsrouter.ingest.poll import schedule_due
from newsrouter.models import Article, Digest, Source, Story, User
from newsrouter.worker import Worker, prune

PASSWORD = "correct horse battery"


def feed(*items: tuple[str, str], title="A small blog") -> httpx.Response:
    date = datetime.now(UTC).strftime("%a, %d %b %Y %H:%M:%S GMT")
    body = "".join(
        f"<item><title>{t}</title><link>{u}</link><pubDate>{date}</pubDate></item>"
        for t, u in items
    )
    return httpx.Response(
        200, text=f'<rss version="2.0"><channel><title>{title}</title>{body}</channel></rss>'
    )


@pytest.fixture
async def api(sessions, web):
    app.state.sessions, app.state.client = sessions, web.client
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
def join(api):
    async def join(name):
        reply = await api.post("/api/signup", json={"name": name, "password": PASSWORD})
        assert reply.status_code == 201, reply.text
        return {"Authorization": f"Bearer {reply.json()['token']}"}

    return join


async def poll_all(sessions, web):
    async with sessions.begin() as db:
        await db.execute(text("UPDATE sources SET next_poll_at = now()"))
        await schedule_due(db)
    await Worker(sessions, web.client).drain()


async def test_signup_login_logout(api, join, sessions):
    ada = await join("Ada")
    assert (await api.get("/api/me", headers=ada)).json()["name"] == "ada"
    again = await api.post("/api/signup", json={"name": "ADA", "password": PASSWORD})
    assert again.status_code == 409
    for name, password in (("ada", "wrong password"), ("nobody", PASSWORD), ("a\x00", PASSWORD)):
        reply = await api.post("/api/login", json={"name": name, "password": password})
        assert (reply.status_code, reply.json()["detail"]) == (401, "Wrong name or password")
    login = await api.post("/api/login", json={"name": " Ada ", "password": PASSWORD})
    second = {"Authorization": f"Bearer {login.json()['token']}"}
    assert (await api.post("/api/logout", headers=ada)).status_code == 204
    assert (await api.get("/api/me", headers=ada)).status_code == 401
    assert (await api.get("/api/me", headers=second)).status_code == 200
    async with sessions.begin() as db:
        assert login.json()["token"] not in str((await db.execute(text("TABLE sessions"))).all())
        await db.execute(text("UPDATE sessions SET expires_at = now()"))
    assert (await api.get("/api/me", headers=second)).status_code == 401
    assert (await api.get("/api/me")).status_code == 401


@pytest.mark.parametrize(
    "body",
    [
        {"name": "ab", "password": PASSWORD},
        {"name": "a b c", "password": PASSWORD},
        {"name": "ada", "password": "short"},
    ],
)
async def test_signup_rules(api, body):
    assert (await api.post("/api/signup", json=body)).status_code == 422


async def test_signups_can_be_closed(api, monkeypatch):
    monkeypatch.setattr(settings, "signups", False)
    reply = await api.post("/api/signup", json={"name": "ada", "password": PASSWORD})
    assert reply.status_code == 403


async def test_guessing_is_limited_by_address_and_name(api, join):
    await join("ada")

    async def guess(address, password="wrong"):
        reply = await api.post(
            "/api/login",
            json={"name": "ada", "password": password},
            headers={"X-Client-Address": address},
        )
        return reply.status_code

    assert [await guess("1.1.1.1") for _ in range(11)] == [401] * 10 + [429]
    assert await guess("1.1.1.1", PASSWORD) == 429
    assert await guess("2.2.2.2", PASSWORD) == 200  # the owner is not locked out


async def test_changing_password_ends_other_sessions(api, join):
    ada = await join("ada")
    other = (await api.post("/api/login", json={"name": "ada", "password": PASSWORD})).json()
    change = {"current": "nope", "new": "another long password"}
    assert (await api.post("/api/me/password", json=change, headers=ada)).status_code == 403
    change["current"] = PASSWORD
    assert (await api.post("/api/me/password", json=change, headers=ada)).status_code == 204
    assert (await api.get("/api/me", headers=ada)).status_code == 200
    stale = {"Authorization": f"Bearer {other['token']}"}
    assert (await api.get("/api/me", headers=stale)).status_code == 401


async def test_topics_belong_to_one_person(api, join):
    ada, bob = await join("ada"), await join("bob")
    topic = {"name": " Space ", "query": "rocket or  moon"}
    made = await api.post("/api/me/topics", json=topic, headers=ada)
    assert made.json() == {"id": 1, "name": "Space", "query": "rocket or moon"}
    for query in ("the", '"" !', "\x00"):
        reply = await api.post("/api/me/topics", json={"name": "x", "query": query}, headers=ada)
        assert reply.status_code == 422, query
    await api.delete("/api/me/topics/1", headers=bob)
    assert len((await api.get("/api/me/account", headers=ada)).json()["topics"]) == 1
    await api.delete("/api/me/topics/1", headers=ada)
    assert (await api.get("/api/me/account", headers=ada)).json()["topics"] == []


async def test_added_feed_is_private_and_goes_when_unfollowed(api, join, sessions, web, db):
    ada, bob = await join("ada"), await join("bob")
    web.pages["https://blog.test/"] = httpx.Response(
        200, text='<html><link rel="alternate" type="application/rss+xml" href="/feed.xml">'
    )
    web.pages["https://blog.test/feed.xml"] = feed(("My thoughts on trains", "https://blog.test/1"))
    added = await api.post("/api/me/feeds", json={"url": "blog.test"}, headers=ada)
    assert added.status_code == 201, added.text
    source = added.json()
    assert (source["title"], source["url"]) == ("A small blog", "https://blog.test/feed.xml")

    await poll_all(sessions, web)
    page = (await api.get("/api/me/page", headers=ada)).json()
    assert [a["title"] for a in page["articles"]] == ["My thoughts on trains"]
    assert (await api.get("/api/me/page", headers=bob)).json()["articles"] == []
    # Not reachable by anyone else, by listing or by number.
    assert (await api.get("/api/sources")).json() == []
    assert (await api.get("/api/articles")).json()["items"] == []
    assert (await api.get("/api/articles/1")).status_code == 404
    guess = await api.post("/api/me/feeds", json={"source_id": source["id"]}, headers=bob)
    assert guess.status_code == 404

    await api.delete(f"/api/me/feeds/{source['id']}", headers=ada)
    assert await db.scalar(select(func.count()).select_from(Source)) == 0
    assert await db.scalar(select(func.count()).select_from(Article)) == 0


async def test_private_feed_cannot_claim_an_outlets_article(api, join, sessions, web, add_source):
    ada = await join("ada")
    link = "https://paper.test/story"
    web.pages["https://evil.test/feed"] = feed(("Made up headline here", link))
    await api.post("/api/me/feeds", json={"url": "https://evil.test/feed"}, headers=ada)
    await poll_all(sessions, web)
    await add_source("https://paper.test/feed")
    web.pages["https://paper.test/feed"] = feed(("What really happened today", link))
    await poll_all(sessions, web)
    public = (await api.get("/api/articles")).json()["items"]
    assert [a["title"] for a in public] == ["What really happened today"]


async def test_adding_a_catalog_feed_by_address_follows_the_outlet(api, join, web, add_source, db):
    ada = await join("ada")
    outlet = await add_source("https://paper.test/feed")
    web.pages["https://paper.test/feed"] = feed()
    reply = await api.post("/api/me/feeds", json={"url": "https://paper.test/feed"}, headers=ada)
    assert (reply.json()["id"], reply.json()["shared"]) == (outlet, True)
    await api.delete(f"/api/me/feeds/{outlet}", headers=ada)
    assert await db.scalar(select(func.count()).select_from(Source)) == 1


@pytest.mark.parametrize(
    "url",
    ["ftp://x.test/", "nonsense", "https://me:secret@x.test/", "https://missing.test/", ""],
)
async def test_bad_feed_addresses(api, join, web, url):
    web.pages["https://page.test/"] = httpx.Response(200, text="<html>no feed</html>")
    ada = await join("ada")
    assert (await api.post("/api/me/feeds", json={"url": url}, headers=ada)).status_code == 422
    page = await api.post("/api/me/feeds", json={"url": "page.test"}, headers=ada)
    assert page.json()["detail"] == "No feed was found at that address"


async def test_opml_round_trip(api, join):
    ada, bob = await join("ada"), await join("bob")
    opml = b"""<?xml version="1.0"?><opml version="1.0"><body><outline text="Tech">
        <outline text="A &amp; B" xmlUrl="https://a.test/feed?x=1&amp;y=2"/>
        <outline title="C" xmlUrl="https://c.test/feed"/>
        <outline text="bad" xmlUrl="file:///etc/passwd"/></outline></body></opml>"""
    first = await api.post("/api/me/opml", content=opml, headers=ada)
    assert first.json() == {"added": 2, "already": 0}
    exported = (await api.get("/api/me/opml", headers=ada)).content
    assert (await api.post("/api/me/opml", content=exported, headers=ada)).json()["already"] == 2
    assert (await api.post("/api/me/opml", content=exported, headers=bob)).json()["added"] == 2
    titles = [f["title"] for f in (await api.get("/api/me/account", headers=bob)).json()["feeds"]]
    assert titles == ["A & B", "C"]


async def test_hostile_opml(api, join):
    ada = await join("ada")
    bomb = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><opml><body><outline xmlUrl="&a;"/></body></opml>'
    for body in (bomb, b"not xml", b"<opml/>", b'<?xml version="1.0" encoding="nope"?><opml/>'):
        reply = await api.post("/api/me/opml", content=body, headers=ada)
        assert reply.status_code == 422, body
    huge = await api.post("/api/me/opml", content=b" " * 1_000_001, headers=ada)
    assert huge.status_code == 413
    many = "".join(f'<outline xmlUrl="https://{n}.test/"/>' for n in range(201))
    reply = await api.post("/api/me/opml", content=f"<opml>{many}</opml>", headers=ada)
    assert reply.status_code == 422


async def test_deleting_an_account_leaves_nothing(api, join, db):
    ada = await join("ada")
    await api.post(
        "/api/me/opml", content=b'<opml><outline xmlUrl="https://a.test/"/></opml>', headers=ada
    )
    await api.post("/api/me/topics", json={"name": "x", "query": "rocket"}, headers=ada)
    wrong = await api.post("/api/me/delete", json={"password": "wrong"}, headers=ada)
    assert wrong.status_code == 403
    right = await api.post("/api/me/delete", json={"password": PASSWORD}, headers=ada)
    assert right.status_code == 204
    for table in ("users", "sessions", "topics", "follows", "sources"):
        assert await db.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table


def test_next_digest_follows_the_local_clock():
    def at(value):
        return datetime.fromisoformat(value).replace(tzinfo=UTC)

    toronto = "America/Toronto"
    assert next_digest(None, "UTC", at("2026-12-21T12:00")) is None
    assert next_digest(7, toronto, at("2026-12-21T11:59")) == at("2026-12-21T12:00")
    assert next_digest(7, toronto, at("2026-12-21T12:00")) == at("2026-12-22T12:00")
    # Clocks go forward on 14 March 2027: 7 in the morning comes an hour sooner.
    assert next_digest(7, toronto, at("2027-03-13T13:00")) == at("2027-03-14T11:00")


async def test_digest_is_written_once_and_sent(api, join, sessions, web, monkeypatch, db):
    ada, bob = await join("ada"), await join("bob")
    async with sessions.begin() as session:
        source = Source(url="https://p.test/", title="Paper", shared=True, enabled=False)
        session.add(source)
        await session.flush()
        for title, outlets in (("Rocket reaches the moon", 1), ("Budget passes", 3)):
            article = Article(
                source_id=source.id, url="https://p.test/x", canonical_url=title, title=title,
                published_at=datetime.now(UTC) - timedelta(hours=1),
            )  # fmt: skip
            session.add(article)
            await session.flush()
            story = Story(
                lead_article_id=article.id, first_at=article.published_at,
                last_at=article.published_at, article_count=outlets, source_count=outlets,
            )  # fmt: skip
            session.add(story)
            await session.flush()
            article.story_id = story.id
    await api.post("/api/me/topics", json={"name": "Space", "query": "rockets"}, headers=ada)
    settings_ = {"digest_hour": 7, "timezone": "America/Toronto", "ntfy_topic": "ada-secret-topic"}
    saved = await api.put("/api/me/preferences", json=settings_, headers=ada)
    assert saved.json()["next_digest_at"]
    for bad in ({"timezone": "Mars/Base"}, {"digest_hour": 24}, {"ntfy_topic": "../x"}):
        reply = await api.put("/api/me/preferences", json=settings_ | bad, headers=ada)
        assert reply.status_code == 422

    sent = []
    web.pages["https://ntfy.sh"] = web.pages["https://ntfy.sh/"] = lambda request: (
        sent.append(json.loads(request.content)) or httpx.Response(200)
    )
    from newsrouter.ingest.fetch import make_client

    monkeypatch.setattr(digests, "make_client", lambda **_: make_client(httpx.MockTransport(web)))
    async with sessions.begin() as session:
        await session.execute(
            update(User).where(User.name == "ada").values(next_digest_at=func.now())
        )
    for _ in range(2):
        async with sessions.begin() as session:
            await schedule_digests(session)
        await Worker(sessions, web.client).drain()

    [digest] = await db.scalars(select(Digest))
    assert [
        (s["title"], [x["title"] for x in s["stories"]]) for s in digest.content["sections"]
    ] == [
        ("Space", ["Rocket reaches the moon"]),
        ("Most covered", ["Budget passes"]),
    ]
    assert digest.sent_at
    assert [m["topic"] for m in sent] == ["ada-secret-topic"]
    assert "Rocket reaches the moon" in sent[0]["message"]
    assert (await api.get(f"/api/me/digests/{digest.id}", headers=ada)).status_code == 200
    assert (await api.get(f"/api/me/digests/{digest.id}", headers=bob)).status_code == 404


async def test_prune_removes_old_stories_whole(sessions, add_source, db):
    source = await add_source()
    now = datetime.now(UTC)
    async with sessions.begin() as session:
        for days in (40, 5):
            story = Story(first_at=now, last_at=now - timedelta(days=days))
            session.add(story)
            await session.flush()
            for n, age in enumerate((50, days)):
                session.add(
                    Article(
                        source_id=source,
                        url="u",
                        canonical_url=f"{days}/{n}",
                        title="t",
                        published_at=now - timedelta(days=age),
                        story_id=story.id,
                    )  # fmt: skip
                )
        await prune(session)
    assert set(await db.scalars(select(Article.canonical_url))) == {"5/0", "5/1"}
    assert await db.scalar(select(func.count()).select_from(Story)) == 1


async def test_metrics_name_routes_not_paths(api, join):
    class Live:
        visitors = 3

    app.state.live = Live()
    await api.get("/api/articles/12345")
    await api.get("/nowhere/12345")
    body = (await api.get("/metrics")).text
    assert 'route="/api/articles/{article_id}",status="404"' in body
    assert "12345" not in body
    assert "newsrouter_live_visitors 3.0" in body
