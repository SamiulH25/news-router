"""Prometheus metrics at /metrics. The web server does not pass this path on to visitors."""

import time

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, Histogram, generate_latest
from sqlalchemy import text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from newsrouter.http import Db

router = APIRouter()

REQUESTS = Histogram(
    "newsrouter_request_seconds",
    "Time to answer API requests",
    ["method", "route", "status"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 10),
)
VISITORS = Gauge("newsrouter_live_visitors", "Open live-update connections in this process")
JOBS = Gauge("newsrouter_jobs", "Jobs by kind and state", ["kind", "state"])
OLDEST_JOB = Gauge("newsrouter_oldest_ready_job_seconds", "How long the oldest ready job waited")
SOURCES = Gauge("newsrouter_sources", "Polled feeds by result of the last poll", ["result"])
UNGROUPED = Gauge("newsrouter_articles_ungrouped", "Articles waiting to be put into a story")


class Timing:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Live connections stay open for hours, so their duration says nothing.
        if scope["type"] != "http" or scope["path"] in ("/api/live", "/metrics"):
            await self.app(scope, receive, send)
            return
        started, status = time.perf_counter(), 500

        async def watch(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        finally:
            # The pattern, not the path: one series per route, however many stories there are.
            route = getattr(scope.get("route"), "path", "unknown")
            method = scope["method"] if route != "unknown" else "any"
            REQUESTS.labels(method, route, status).observe(time.perf_counter() - started)


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request, db: Db) -> Response:
    VISITORS.set(request.app.state.live.visitors)
    JOBS.clear()
    for kind, state, count in await db.execute(
        text("SELECT kind, state, count(*) FROM jobs GROUP BY kind, state")
    ):
        JOBS.labels(kind, state).set(count)
    row = (
        await db.execute(
            text("""
                SELECT
                    (SELECT coalesce(extract(epoch FROM now() - min(run_at)), 0)::float8 FROM jobs
                     WHERE state = 'queued' AND run_at <= now()),
                    (SELECT count(*) FROM sources WHERE enabled AND last_error IS NULL),
                    (SELECT count(*) FROM sources WHERE enabled AND last_error IS NOT NULL),
                    (SELECT count(*) FROM articles a JOIN sources s ON s.id = a.source_id
                     WHERE a.story_id IS NULL AND s.language = 'en' AND s.shared)
            """)
        )
    ).one()
    OLDEST_JOB.set(row[0])
    SOURCES.labels("ok").set(row[1])
    SOURCES.labels("failing").set(row[2])
    UNGROUPED.set(row[3])
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
