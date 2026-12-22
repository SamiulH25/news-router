"""Tells open pages that stories changed, through Postgres LISTEN/NOTIFY.

Workers announce in the transaction that changes the stories. Each API process holds one listening
connection and passes announcements on to its own visitors.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable

import psycopg
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

CHANNEL = "stories"
MAX_VISITORS = 1000
HEARTBEAT_SECONDS = 20
RECONNECT_SECONDS = 5


async def announce(db: AsyncSession, articles: int) -> None:
    await db.execute(
        text("SELECT pg_notify(:channel, :message)"),
        {"channel": CHANNEL, "message": json.dumps({"articles": articles})},
    )


class Broadcaster:
    def __init__(self, database_url: str, on_change: Callable[[], None] = lambda: None):
        self._on_change = on_change
        url = make_url(database_url).set(drivername="postgresql")
        self._dsn = url.render_as_string(hide_password=False)
        self._visitors: set[asyncio.Queue[str]] = set()
        self.listening = asyncio.Event()

    async def __aenter__(self) -> "Broadcaster":
        self._task = asyncio.create_task(self._listen())
        return self

    async def __aexit__(self, *_) -> None:
        self._task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._task

    @property
    def visitors(self) -> int:
        return len(self._visitors)

    @property
    def full(self) -> bool:
        return len(self._visitors) >= MAX_VISITORS

    async def stream(self) -> AsyncIterator[str]:
        inbox: asyncio.Queue[str] = asyncio.Queue(maxsize=10)
        self._visitors.add(inbox)
        try:
            yield "retry: 10000\n\n"
            while True:
                try:
                    message = await asyncio.wait_for(inbox.get(), HEARTBEAT_SECONDS)
                    yield f"event: stories\ndata: {message}\n\n"
                except TimeoutError:
                    yield ": still here\n\n"  # keeps proxies from closing the connection
        finally:
            self._visitors.discard(inbox)

    async def _listen(self) -> None:
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self._dsn, autocommit=True
                ) as connection:
                    await connection.execute(f"LISTEN {CHANNEL}")
                    self.listening.set()
                    self._on_change()  # something may have been missed until now
                    async for notice in connection.notifies():
                        self._on_change()
                        for inbox in self._visitors:
                            # A visitor too slow to keep up misses a hint, nothing more.
                            with contextlib.suppress(asyncio.QueueFull):
                                inbox.put_nowait(notice.payload)
            except psycopg.Error as exc:
                logger.warning("Live updates interrupted: %s", exc)
            self.listening.clear()
            await asyncio.sleep(RECONNECT_SECONDS)
