import asyncio

from sqlalchemy import func, select

from newsrouter import queue
from newsrouter.config import settings
from newsrouter.models import Job
from newsrouter.worker import Worker


async def add(sessions, kind="work", count=1):
    async with sessions.begin() as db:
        for _ in range(count):
            await queue.enqueue(db, kind)


async def test_crash_timeout_and_unknown_kind_are_recorded(sessions, db, monkeypatch):
    monkeypatch.setattr(settings, "job_timeout_seconds", 0.05)

    async def crash(*_):
        raise ValueError("boom")

    async def hang(*_):
        await asyncio.sleep(10)

    for kind in ("crash", "hang", "mystery"):
        await add(sessions, kind)
    await Worker(sessions, None, {"crash": crash, "hang": hang}).drain()
    errors = {k: e for k, e in await db.execute(select(Job.kind, Job.last_error))}
    assert errors["crash"] == "ValueError: boom"
    assert errors["hang"].startswith("TimeoutError")
    assert "No handler" in errors["mystery"]
    assert await db.scalar(select(func.count()).where(Job.state == "queued")) == 3


async def test_stop_finishes_running_jobs_and_respects_concurrency(sessions, db, monkeypatch):
    monkeypatch.setattr(settings, "worker_concurrency", 3)
    active = peak = 0
    full = asyncio.Event()

    async def work(sessions, _client, job):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        if active == 3:
            full.set()
        await asyncio.sleep(0.1)
        active -= 1
        async with sessions.begin() as tx:
            await queue.complete(tx, job)

    await add(sessions, count=9)
    worker = Worker(sessions, None, {"work": work})
    running = asyncio.create_task(worker.run())
    await asyncio.wait_for(full.wait(), 5)
    worker.stopping.set()
    await asyncio.wait_for(running, 5)
    assert (active, peak) == (0, 3)
    assert await db.scalar(select(func.count()).where(Job.state == "running")) == 0
