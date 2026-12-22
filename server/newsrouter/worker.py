"""Runs jobs. Start as many of these processes as needed; they coordinate through Postgres."""

import asyncio
import contextlib
import logging
import signal
import time
from collections.abc import Awaitable, Callable

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from newsrouter import queue
from newsrouter.accounts.digest import (
    SEND_DIGEST,
    WRITE_DIGEST,
    schedule_digests,
    send_digest,
    write_digest,
)
from newsrouter.config import settings
from newsrouter.db import make_engine, make_sessions
from newsrouter.ingest.fetch import make_client
from newsrouter.ingest.poll import POLL_SOURCE, poll_source, schedule_due
from newsrouter.stories import embedding
from newsrouter.stories.jobs import GROUP_ARTICLES, group_articles, schedule_grouping

logger = logging.getLogger(__name__)

Sessions = async_sessionmaker[AsyncSession]
# A handler settles its own job, in the same transaction as the work it did.
Handler = Callable[[Sessions, httpx.AsyncClient, queue.Claimed], Awaitable[None]]

HANDLERS: dict[str, Handler] = {
    POLL_SOURCE: poll_source,
    GROUP_ARTICLES: group_articles,
    WRITE_DIGEST: write_digest,
    SEND_DIGEST: send_digest,
}
PRUNE_EVERY_SECONDS = 3600


class Worker:
    def __init__(
        self,
        sessions: Sessions,
        client: httpx.AsyncClient,
        handlers: dict[str, Handler] | None = None,
    ):
        self.sessions = sessions
        self.client = client
        self.handlers = HANDLERS if handlers is None else handlers
        self.stopping = asyncio.Event()
        self._running: set[asyncio.Task] = set()

    async def run(self) -> None:
        maintenance = asyncio.create_task(self._maintain())
        try:
            while not self.stopping.is_set():
                started = await self._start_jobs()
                if self._running and len(self._running) >= settings.worker_concurrency:
                    await asyncio.wait(self._running, return_when=asyncio.FIRST_COMPLETED)
                elif not started:
                    await self._pause(settings.worker_idle_seconds)
        finally:
            maintenance.cancel()
            await asyncio.gather(maintenance, return_exceptions=True)
            if self._running:
                logger.info("Finishing %s running job(s)", len(self._running))
                await asyncio.wait(self._running)

    async def drain(self) -> int:
        """Run every job that is ready now, then return how many ran."""
        total = 0
        while (started := await self._start_jobs()) or self._running:
            total += started
            if self._running:
                await asyncio.wait(self._running, return_when=asyncio.FIRST_COMPLETED)
        return total

    async def _start_jobs(self) -> int:
        free = settings.worker_concurrency - len(self._running)
        if free <= 0:
            return 0
        try:
            async with self.sessions.begin() as db:
                jobs = await queue.claim(db, free, settings.job_lease_seconds)
        except Exception:
            logger.exception("Could not claim jobs")
            return 0
        for job in jobs:
            task = asyncio.create_task(self._run_job(job))
            self._running.add(task)
            task.add_done_callback(self._running.discard)
        return len(jobs)

    async def _run_job(self, job: queue.Claimed) -> None:
        try:
            handler = self.handlers.get(job.kind)
            if handler is None:
                raise LookupError(f"No handler for job kind {job.kind!r}")
            async with asyncio.timeout(settings.job_timeout_seconds):
                await handler(self.sessions, self.client, job)
        except Exception as exc:
            logger.exception("Job %s (%s) failed", job.id, job.kind)
            try:
                async with self.sessions.begin() as db:
                    await queue.fail(db, job, f"{type(exc).__name__}: {exc}")
            except Exception:
                # The lease will run out and the job will be retried.
                logger.exception("Could not record the failure of job %s", job.id)

    async def _maintain(self) -> None:
        last_prune = 0.0
        while True:
            try:
                async with self.sessions.begin() as db:
                    expired = await queue.requeue_expired(db)
                    await schedule_due(db)
                    await schedule_grouping(db)
                    await schedule_digests(db)
                if expired:
                    logger.warning("Took back %s job(s) with an expired lease", expired)
                if not last_prune or time.monotonic() - last_prune > PRUNE_EVERY_SECONDS:
                    async with self.sessions.begin() as db:
                        await queue.prune(db, settings.job_retention_days)
                        await prune(db)
                    last_prune = time.monotonic()
            except Exception:
                logger.exception("Maintenance failed")
            await asyncio.sleep(settings.schedule_every_seconds)

    async def _pause(self, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.stopping.wait(), seconds)


async def prune(db: AsyncSession) -> None:
    """Delete old stories whole, so a story still running keeps its beginning."""
    cutoff = {"days": settings.retention_days}
    for query in (
        "DELETE FROM articles WHERE story_id IN "
        "(SELECT id FROM stories WHERE last_at < now() - make_interval(days => :days))",
        "DELETE FROM stories WHERE last_at < now() - make_interval(days => :days)",
        "DELETE FROM articles WHERE story_id IS NULL "
        "AND published_at < now() - make_interval(days => :days)",
        "DELETE FROM digests WHERE created_at < now() - make_interval(days => :days)",
    ):
        await db.execute(text(query), cutoff)
    await db.execute(text("DELETE FROM sessions WHERE expires_at < now()"))
    await db.execute(text("DELETE FROM limits WHERE resets_at < now()"))


async def main() -> None:
    # Before taking jobs, so a first download does not count against a job timeout.
    await asyncio.to_thread(embedding.load)
    engine = make_engine()
    try:
        async with make_client() as client:
            worker = Worker(make_sessions(engine), client)
            loop = asyncio.get_running_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, worker.stopping.set)
            logger.info("Worker started (%s jobs at once)", settings.worker_concurrency)
            await worker.run()
    finally:
        await engine.dispose()
