"""Load test: `python -m bench.load DATABASE_URL API_URL [WEB_URL]`, about a minute.

Fills an EMPTY, migrated database with made-up news on the first run, then measures the running
servers on it. Everything runs on one machine, so the client competes with what it measures.
"""

import argparse
import asyncio
import json
import random
import time
from urllib.parse import urlsplit

from sqlalchemy import text

from newsrouter import live, queue
from newsrouter.db import make_engine, make_sessions
from newsrouter.worker import Worker

ARTICLES = 100_000  # what the catalog collects in about two months; the site keeps one
STORIES = 40_000
SECONDS = 6
CLIENTS = 32
VISITORS = 900
JOBS = 5_000

FILL = [
    "SELECT setseed(0.5)",
    """INSERT INTO sources (url, title, shared, next_poll_at)
       SELECT 'https://outlet' || n || '.test/feed', 'Outlet ' || n, true, now() + interval '1 year'
       FROM generate_series(1, 48) n""",
    """INSERT INTO stories (first_at, last_at)
       SELECT t, t FROM (SELECT now() - random() * interval '30 days' AS t
                         FROM generate_series(1, :stories)) x""",
    # The power makes a few stories much larger than the rest, as in real news.
    r"""INSERT INTO articles (source_id, url, canonical_url, title, summary, published_at, story_id)
       SELECT 1 + n % 48, 'https://outlet.test/' || n, 'https://outlet.test/' || n,
              (SELECT string_agg(w[1 + floor(random() * array_length(w, 1))::int + 0 * i], ' ')
               FROM generate_series(1, 9) i WHERE n > 0),
              repeat('Words that stand in for a summary. ', 6),
              s.last_at - random() * interval '12 hours', s.id
       FROM (SELECT n, floor(power(random(), 1.5) * :stories)::int AS story
             FROM generate_series(1, :articles) n) a
       JOIN stories s ON s.id = a.story + (SELECT min(id) FROM stories),
       (SELECT regexp_split_to_array('president court storm market election strike rocket budget
        police minister trade bank climate border hospital league final vote talks attack fire flood
        report leader company workers school energy prices housing appeal ruling launch deal
        protest summit energy tax reform inquiry', '\s+') AS w) words""",
    """UPDATE stories s SET lead_article_id = a.lead, first_at = a.first_at, last_at = a.last_at,
              article_count = a.n, source_count = a.sources
       FROM (SELECT story_id, min(id) AS lead, min(published_at) AS first_at,
                    max(published_at) AS last_at, count(*) AS n,
                    count(DISTINCT source_id) AS sources
             FROM articles GROUP BY story_id) a WHERE a.story_id = s.id""",
    "DELETE FROM stories WHERE article_count = 0",
]


async def fill(sessions) -> None:
    async with sessions.begin() as db:
        if await db.scalar(text("SELECT count(*) FROM articles")):
            if not await db.scalar(text("SELECT count(*) FROM sources WHERE title = 'Outlet 1'")):
                raise SystemExit("This database holds real articles. Use an empty one.")
            return
        for query in FILL:
            query = text(query)
            values = {"articles": ARTICLES, "stories": STORIES}
            await db.execute(query, {k: v for k, v in values.items() if k in query._bindparams})
    async with sessions.kw["bind"].connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text("VACUUM ANALYZE"))


class Connection:
    """A bare HTTP/1.1 client; a full one would spend more time than the server does."""

    def __init__(self, base: str):
        parts = urlsplit(base)
        self.host, self.port = parts.hostname, parts.port or 80

    async def get(self, path: str) -> int:
        if not getattr(self, "writer", None):
            self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
        self.writer.write(f"GET {path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\n\r\n".encode())
        head = (await self.reader.readuntil(b"\r\n\r\n")).decode("latin-1").lower()
        fields = dict(line.split(": ", 1) for line in head.split("\r\n")[1:] if ": " in line)
        if "content-length" in fields:
            await self.reader.readexactly(int(fields["content-length"]))
        else:
            while size := int(await self.reader.readline(), 16):
                await self.reader.readexactly(size + 2)
            await self.reader.readline()
        return int(head.split(" ", 2)[1])


async def measure(name: str, base: str, paths: list[str]) -> None:
    times: list[float] = []
    bad = 0
    end = time.perf_counter() + SECONDS

    async def visitor(seed: int) -> None:
        nonlocal bad
        pick, connection = random.Random(seed), Connection(base)
        while (started := time.perf_counter()) < end:
            bad += await connection.get(pick.choice(paths)) != 200
            times.append(time.perf_counter() - started)

    await asyncio.gather(*(visitor(n) for n in range(CLIENTS)))
    times.sort()
    p50, p95, p99 = (times[int(len(times) * q)] * 1000 for q in (0.5, 0.95, 0.99))
    print(
        f"{name:<22}{len(times) / SECONDS:>8.0f}/s{p50:>8.0f}{p95:>8.0f}{p99:>8.0f} ms"
        + (f"   {bad} FAILED" if bad else "")
    )


async def measure_live(sessions, base: str) -> None:
    connections = [Connection(base) for _ in range(VISITORS)]
    ready, heard = asyncio.Semaphore(0), []

    async def listen(connection: Connection) -> None:
        reader, writer = await asyncio.open_connection(connection.host, connection.port)
        writer.write(b"GET /api/live HTTP/1.1\r\nHost: x\r\n\r\n")
        await reader.readuntil(b"retry:")
        ready.release()
        await reader.readuntil(b"event: stories")
        heard.append(time.perf_counter())
        writer.close()

    tasks = [asyncio.create_task(listen(c)) for c in connections]
    async with asyncio.timeout(30):
        for _ in connections:
            await ready.acquire()
        async with sessions.begin() as db:
            await live.announce(db, 1)
        sent = time.perf_counter()
        await asyncio.gather(*tasks)
    heard = sorted(t - sent for t in heard)
    print(
        f"Live update to {VISITORS} visitors: "
        f"half within {heard[VISITORS // 2] * 1000:.0f} ms, all within {heard[-1] * 1000:.0f} ms"
    )


async def measure_queue(sessions) -> None:
    async def handler(sessions, _client, job):
        async with sessions.begin() as db:
            await queue.complete(db, job)

    async with sessions.begin() as db:
        await db.execute(text("DELETE FROM jobs"))
        await db.execute(
            text("INSERT INTO jobs (kind, payload) SELECT 'bench', CAST(:p AS jsonb) "
                 "FROM generate_series(1, :n)"),
            {"p": json.dumps({}), "n": JOBS},
        )  # fmt: skip
    started = time.perf_counter()
    done = await Worker(sessions, None, {"bench": handler}).drain()
    print(f"Job queue, one worker: {done / (time.perf_counter() - started):.0f} empty jobs/s")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("api")
    parser.add_argument("web", nargs="?")
    args = parser.parse_args()
    engine = make_engine(args.database)
    sessions = make_sessions(engine)
    await fill(sessions)
    async with sessions() as db:
        articles = await db.scalar(text("SELECT count(*) FROM articles"))
        ids = list(
            await db.scalars(
                text("SELECT id FROM stories WHERE last_at > now() - interval '3 days' "
                     "ORDER BY source_count DESC LIMIT 500")
            )
        )  # fmt: skip
    print(f"{articles} articles, {CLIENTS} clients at once, {SECONDS} s each")
    print(f"{'':<22}{'':>10}{'p50':>8}{'p95':>8}{'p99':>8}")
    searches = ["rocket", "storm+flood", "election+-vote", "budget+or+tax", "minister"]
    await measure("API front page", args.api, ["/api/stories"])
    await measure("API story", args.api, [f"/api/stories/{n}" for n in ids])
    await measure("API search", args.api, [f"/api/stories?q={q}&min_sources=1" for q in searches])
    if args.web:
        await measure("Site front page", args.web, ["/"])
        await measure("Site story page", args.web, [f"/story/{n}" for n in ids])
    await measure_live(sessions, args.api)
    await measure_queue(sessions)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
