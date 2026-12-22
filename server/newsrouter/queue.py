"""A small job queue on Postgres.

Workers claim rows with FOR UPDATE SKIP LOCKED, so they never block each other or take the same
job. Delivery is at-least-once: a claim is a lease, and if a worker dies its jobs are claimed
again once the lease runs out. Each claim carries a number, so a worker that lost its lease
cannot settle a job someone else now holds. Handlers must therefore be safe to run twice.
"""

import json
import random
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

MAX_BACKOFF_SECONDS = 3600


@dataclass(frozen=True, slots=True)
class Claimed:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    claim: int


async def enqueue(
    db: AsyncSession,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    dedupe_key: str | None = None,
    delay: float = 0,
    max_attempts: int = 4,
) -> int | None:
    """Add a job. Returns None if an unfinished job already has this dedupe_key."""
    return await db.scalar(
        text("""
            INSERT INTO jobs (kind, payload, dedupe_key, run_at, max_attempts)
            VALUES (:kind, CAST(:payload AS jsonb), :key,
                    now() + make_interval(secs => :delay), :max_attempts)
            ON CONFLICT (dedupe_key) WHERE state IN ('queued', 'running') DO NOTHING
            RETURNING id
        """),
        {
            "kind": kind,
            "payload": json.dumps(payload or {}),
            "key": dedupe_key,
            "delay": delay,
            "max_attempts": max_attempts,
        },
    )


async def claim(db: AsyncSession, limit: int, lease_seconds: float) -> list[Claimed]:
    rows = await db.execute(
        text("""
            UPDATE jobs SET state = 'running', attempts = attempts + 1, claim = claim + 1,
                            leased_until = now() + make_interval(secs => :lease)
            WHERE id IN (
                SELECT id FROM jobs WHERE state = 'queued' AND run_at <= now()
                ORDER BY run_at LIMIT :limit FOR UPDATE SKIP LOCKED
            )
            RETURNING id, kind, payload, attempts, max_attempts, claim
        """),
        {"limit": limit, "lease": lease_seconds},
    )
    return [Claimed(*row) for row in rows]


async def requeue_expired(db: AsyncSession) -> int:
    """Take back jobs whose worker vanished. One that is out of attempts is marked dead."""
    result = await db.execute(
        text("""
            UPDATE jobs SET
                state = CASE WHEN attempts >= max_attempts THEN 'dead' ELSE 'queued' END,
                finished_at = CASE WHEN attempts >= max_attempts THEN now() END,
                run_at = now(), leased_until = NULL, last_error = 'lease expired'
            WHERE id IN (
                SELECT id FROM jobs WHERE state = 'running' AND leased_until < now()
                FOR UPDATE SKIP LOCKED
            )
        """)
    )
    return result.rowcount


async def complete(db: AsyncSession, job: Claimed) -> bool:
    """False if the lease was lost; the caller should roll back any work in this transaction."""
    return await _settle(db, job, "state = 'done', finished_at = now(), last_error = NULL")


async def fail(
    db: AsyncSession, job: Claimed, error: str, *, retry: bool = True, delay: float | None = None
) -> bool:
    """Retry later with exponential backoff, or mark the job dead."""
    if not retry or job.attempts >= job.max_attempts:
        return await _settle(
            db, job, "state = 'dead', finished_at = now(), last_error = :error", error=error[:2000]
        )
    if delay is None:
        delay = min(30 * 2 ** (job.attempts - 1), MAX_BACKOFF_SECONDS) * random.uniform(0.8, 1.2)
    return await _settle(
        db,
        job,
        "state = 'queued', run_at = now() + make_interval(secs => :delay), last_error = :error",
        error=error[:2000],
        delay=delay,
    )


async def snooze(db: AsyncSession, job: Claimed, delay: float) -> bool:
    """Put a job back without using up an attempt."""
    return await _settle(
        db,
        job,
        "state = 'queued', run_at = now() + make_interval(secs => :delay), attempts = attempts - 1",
        delay=delay,
    )


async def _settle(db: AsyncSession, job: Claimed, changes: str, **params: Any) -> bool:
    result = await db.execute(
        text(f"""
            UPDATE jobs SET {changes}, leased_until = NULL
            WHERE id = :id AND state = 'running' AND claim = :claim
        """),
        {"id": job.id, "claim": job.claim, **params},
    )
    return result.rowcount == 1


async def prune(db: AsyncSession, days: int) -> int:
    result = await db.execute(
        text("DELETE FROM jobs WHERE finished_at < now() - make_interval(days => :days)"),
        {"days": days},
    )
    return result.rowcount
