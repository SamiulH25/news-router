import asyncio

import pytest
from sqlalchemy import text

from newsrouter import live


async def test_announcement_reaches_visitors_only_after_commit(database_url, sessions):
    async with live.Broadcaster(database_url) as broadcaster:
        await asyncio.wait_for(broadcaster.listening.wait(), 5)
        stream = broadcaster.stream()
        assert (await anext(stream)).startswith("retry")
        waiting = asyncio.create_task(anext(stream))
        async with sessions() as db:
            await live.announce(db, 3)
            await asyncio.sleep(0.1)
            assert not waiting.done()
            await db.commit()
        assert await asyncio.wait_for(waiting, 5) == 'event: stories\ndata: {"articles": 3}\n\n'
        await stream.aclose()
        assert not broadcaster._visitors


async def test_listener_survives_losing_its_connection(database_url, sessions, monkeypatch):
    monkeypatch.setattr(live, "RECONNECT_SECONDS", 0.05)
    async with live.Broadcaster(database_url) as broadcaster:
        await asyncio.wait_for(broadcaster.listening.wait(), 5)
        broadcaster.listening.clear()
        async with sessions.begin() as db:
            await db.execute(
                text("""SELECT pg_terminate_backend(pid) FROM pg_stat_activity
                        WHERE query LIKE 'LISTEN%' AND pid <> pg_backend_pid()""")
            )
        await asyncio.wait_for(broadcaster.listening.wait(), 5)


async def test_quiet_stream_sends_heartbeats(database_url, monkeypatch):
    monkeypatch.setattr(live, "HEARTBEAT_SECONDS", 0.01)
    stream = live.Broadcaster(database_url).stream()
    await anext(stream)
    assert (await anext(stream)).startswith(":")
    with pytest.raises(StopAsyncIteration):
        await stream.aclose()
        await anext(stream)
