# News Router v2

News Router groups coverage of the same event from many outlets into one live **story**: who
covered it, how their headlines differ, what changed over time, and what only one outlet reports.

v2 is a rewrite on the `v2` branch. The new code is in `server/`. `backend/`, `frontend/`,
`scripts/` and the root `docker-compose.yml` are still v1; they stay until their replacement
exists, then go. v2 has no user interface yet.

## Plan

| Step | Scope | Status |
|---|---|---|
| 1 | Database, job queue, feed ingestion, read-only API | **Done** |
| 2 | Embeddings and story clustering, scored on a hand-labelled set | Next |
| 3 | Front page, story page and outlet comparison (new SvelteKit app) | |
| 4 | Accounts, topics, live updates (server-sent events), digests, OPML, adding feeds | |
| 5 | Public demo without login, load test, metrics, README with measured results | |

AI-written summaries are out of scope until these are finished.

## How ingestion works

```
sources --schedule_due--> jobs --claim--> poll_source: reserve host slot -> fetch -> parse -> store
```

- **Processes.** `newsrouter serve` is the API and `newsrouter worker` does everything else. Any
  number of workers can run; there is no leader, and Postgres is the only shared state.
- **Queue** (`queue.py`). Claims use `FOR UPDATE SKIP LOCKED`. A claim is a lease with a number;
  if a worker dies, another takes the job when the lease expires, and the old holder can no longer
  settle it. Articles and the job's completion commit in one transaction, so a job that runs
  twice stores its result once.
- **Politeness** (`fetch.py`). Requests to one host are spaced across all workers by an atomic
  upsert on `hosts`. ETag and Last-Modified are sent back, and Retry-After is respected.
- **Schedule** (`poll.py`). The interval shrinks when a poll finds articles and grows when it does
  not, between 5 and 60 minutes. Failing sources back off to at most a day.
- **Articles** (`parse.py`). Unique by URL without tracking parameters. Entries older than 72
  hours are skipped.
- **Revisions.** Every change to an article's headline or summary is kept in `article_revisions`.
  Only the source that first brought an article in may revise it.

## Decisions and lessons

- **Postgres as the queue, not Redis/Celery.** It lets results and job state commit together and
  leaves one service to run. The volume (a poll per source every few minutes) is far below where
  that would hurt.
- **Undated entries are dropped.** CNN's retired feed still serves undated stories from 2023,
  which were first stored as new.
- **A feed can be dead and still answer 200.** 5 of the 45 v1 outlets were. `newest_entry_at`
  records this, and `/api/stats` counts such feeds as `sources_stale`. CNN and Prothom Alo were
  removed; Daily Star, ANSA and NHK moved to working URLs.
- **Toronto Star answers 429** to our requests, so it currently yields nothing.
- **Not every outlet is in English** (`sources.language`). Step 2 must use a multilingual
  embedding model or cluster only English at first.
- **Before users can add feeds (step 4),** fetching must refuse private addresses, including after
  redirects and DNS changes. Today only catalog URLs are fetched, so there is no such guard.
- **pgvector is not used yet.** The Postgres bundled for tests ships a pgvector build that crashes
  with an illegal instruction on the main development machine, so step 2 needs Docker there or
  another build.
