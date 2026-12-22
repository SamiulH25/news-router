import asyncio

from sqlalchemy import text

from newsrouter import queue
from newsrouter.models import Job


async def claim(sessions, limit=10, lease=60):
    async with sessions.begin() as db:
        return await queue.claim(db, limit, lease)


async def add(sessions, **kwargs):
    async with sessions.begin() as db:
        return await queue.enqueue(db, "work", **kwargs)


async def expire(sessions):
    async with sessions.begin() as db:
        await db.execute(text("UPDATE jobs SET leased_until = now() - interval '1 second'"))
        return await queue.requeue_expired(db)


async def test_concurrent_workers_never_claim_the_same_job(sessions):
    for n in range(60):
        await add(sessions, payload={"n": n})
    batches = await asyncio.gather(*(claim(sessions, limit=7) for _ in range(12)))
    ids = [job.id for batch in batches for job in batch]
    ids += [job.id for job in await claim(sessions, limit=100)]
    assert sorted(ids) == list(range(1, 61))


async def test_claim_skips_rows_another_transaction_holds(sessions):
    await add(sessions)
    await add(sessions)
    async with sessions.begin() as first, sessions.begin() as second:
        a = await queue.claim(first, 1, 60)
        b = await asyncio.wait_for(queue.claim(second, 5, 60), 2)
    assert {a[0].id, b[0].id} == {1, 2}
    assert len(b) == 1


async def test_dedupe_key_is_held_until_the_job_finishes(sessions):
    assert await add(sessions, dedupe_key="k")
    assert await add(sessions, dedupe_key="k") is None
    [job] = await claim(sessions)
    assert await add(sessions, dedupe_key="k") is None
    async with sessions.begin() as db:
        assert await queue.complete(db, job)
    assert await add(sessions, dedupe_key="k")


async def test_failed_job_waits_then_dies_after_its_last_attempt(sessions, db):
    await add(sessions, max_attempts=2)
    [job] = await claim(sessions)
    async with sessions.begin() as tx:
        await queue.fail(tx, job, "boom")
    assert await claim(sessions) == []  # backing off

    async with sessions.begin() as tx:
        await tx.execute(text("UPDATE jobs SET run_at = now()"))
    [job] = await claim(sessions)
    async with sessions.begin() as tx:
        await queue.fail(tx, job, "boom again")
    row = await db.get(Job, job.id)
    assert (row.state, row.attempts, row.last_error) == ("dead", 2, "boom again")


async def test_worker_that_lost_its_lease_cannot_settle_the_job(sessions, db):
    await add(sessions)
    [stale] = await claim(sessions)
    assert await expire(sessions) == 1
    [current] = await claim(sessions)

    async with sessions.begin() as tx:
        assert not await queue.complete(tx, stale)
        assert not await queue.fail(tx, stale, "late")
    async with sessions.begin() as tx:
        assert await queue.complete(tx, current)
    assert (await db.get(Job, current.id)).state == "done"


async def test_job_that_keeps_killing_its_worker_ends_up_dead(sessions, db):
    await add(sessions, max_attempts=2)
    for _ in range(2):
        [job] = await claim(sessions)
        await expire(sessions)
    assert await claim(sessions) == []
    assert (await db.get(Job, job.id)).state == "dead"


async def test_snooze_does_not_use_up_an_attempt(sessions):
    await add(sessions)
    [job] = await claim(sessions)
    async with sessions.begin() as db:
        await queue.snooze(db, job, 0)
    [again] = await claim(sessions)
    assert again.attempts == 1
    assert again.claim > job.claim


async def test_prune_removes_only_old_finished_jobs(sessions):
    for _ in range(3):
        await add(sessions)
    jobs = await claim(sessions, limit=2)
    async with sessions.begin() as db:
        for job in jobs:
            await queue.complete(db, job)
        await db.execute(
            text("UPDATE jobs SET finished_at = now() - interval '9 days' WHERE id = :id"),
            {"id": jobs[0].id},
        )
        assert await queue.prune(db, 3) == 1
