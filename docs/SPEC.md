# News Router v2

News Router groups coverage of the same event from many outlets into one live **story**: who
covered it, how their headlines differ, what changed over time, and what only one outlet reports.

The code is in `server/` (Python) and `web/` (SvelteKit); `DESIGN.md` has the interface's rules.
This is version 2, a rewrite. Version 1 was removed from this branch and is in the history of
`master`.

## Plan

| Step | Scope | Status |
|---|---|---|
| 1 | Database, job queue, feed ingestion, read-only API | **Done** |
| 2 | Grouping articles into stories, scored on a labelled set | **Done** |
| 3 | Front page, story page and outlet comparison (new SvelteKit app) | **Done** |
| 4 | Accounts, topics, digests, OPML, adding feeds | **Done** |
| 5 | Public deployment files, load test, metrics, README with measured results | **Done** |

Not done: a hosted public demo (needs a server and a domain), and a check of the grouping labels by
a person. AI-written summaries are out of scope.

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

## How the site works

```
browser <-> web (SvelteKit, renders pages) <-> api (FastAPI) <-> Postgres <- workers
```

- **Pages.** `/` lists the most covered stories on a shared time axis, with search and a 6 hour,
  24 hour or 3 day span. `/story/{id}` lists every outlet's headline in order of publication.
  Both are rendered on the server and work without JavaScript. Browsers never call the API directly.
- **Ranking** (`stories/routes.py`). Number of outlets, halved for every 12 hours since the latest
  article.
- **What only one outlet says** (`stories/compare.py`). A headline word is marked when no other
  outlet uses it in a headline or summary of the story, from three outlets up. It compares words,
  not claims: a synonym gets marked too.
- **Earlier headlines** are shown under an article when the outlet rewrote it.
- **Search** uses Postgres full-text search over headlines, with an index.
- **Live updates** (`live.py`). A worker announces with `NOTIFY` in the transaction that changes
  the stories. Each API process has one `LISTEN` connection and passes announcements to its
  visitors as server-sent events. The page then offers a button; nothing moves while being read.

## How accounts work

- **Sessions** (`accounts/auth.py`). Passwords are hashed with Argon2. The browser holds a random
  token in an HttpOnly cookie; the database keeps only its hash. Changing a password ends the other
  sessions. Login attempts are limited per visitor address and name.
- **The API trusts the web server** to say who is visiting (`X-Client-Address`), so it must not be
  reachable from outside. Behind Caddy, `ADDRESS_HEADER` tells the web server where to look.
- **Topics** are saved headline searches. **Follows** link people to catalog outlets or to feeds
  they added (`accounts/feeds.py`).
- **Added feeds are private** (`sources.shared` is false). Only followers see their articles, which
  are never grouped into the public stories. They are polled while someone follows them and deleted
  with their articles when nobody does. `articles.scope` keeps their articles apart, or a private
  feed could claim a real article's address and keep the outlet's own version out.
- **Fetch guard** (`ingest/guard.py`). It resolves the name, refuses anything but public addresses
  on ports 80 and 443, and connects to the address it checked. Being at the connection, it covers
  redirects and DNS that changes its answer.
- **Digests** (`accounts/digest.py`) are written at the chosen local hour, commit with their job so
  a retry cannot write two, and are then sent to ntfy if asked. A crash right after sending can
  repeat the phone message.
- **Retention.** Stories go 30 days after their latest article, whole.

## Performance and metrics

- **Answer cache** (`cache.py`). Public story answers are kept in the API process until a `NOTIFY`
  says the stories changed, or 10 seconds. A crowd asking for the same thing shares one query.
- **Load test** (`bench/load.py`). Results are in the README. The cached figures ask for at most 500
  different stories, which is what the cache holds, so they are its best case. After caching, the
  limit for the site is rendering pages in one Node process.
- **Metrics** for Prometheus are at `/metrics` on the API: request times by route, jobs, feeds,
  articles waiting and live visitors.

## How grouping works

`worker` queues one `group_articles` job whenever English articles are waiting. It embeds up to 64
of them with a small local model (`stories/embedding.py`), loads every grouped article from the
72 hours around them, and gives each new article to the closest story or starts one
(`stories/grouping.py`). Closeness is half shared words weighted by rarity, half meaning, averaged
over the three most similar members of the story. The story's headline is that of its most
central article.

### Accuracy

`uv run python -m eval.run` scores the production code on `eval/articles.jsonl`: 1,164 English
articles collected on 21 December 2026, with 103 true stories of more than one article. Settings
were chosen on the "dev" half of the stories; the "test" half only measures.

| | Precision | Recall | F1 |
|---|---|---|---|
| Test | 0.864 | 0.889 | **0.876** (95% interval 0.83 to 0.92) |
| Dev | 0.900 | 0.987 | 0.941 |
| Test, no grouping at all | 1.000 | 0.280 | 0.438 |

The same articles grouped by the live worker, in batches, scored 0.880 on the test half.

What to know before quoting these:

- **The labels were made by an AI model** (Claude), not by a person. Candidate groups came from
  several methods blended together; obvious omissions were corrected after looking at where the
  grouping disagreed. **A person should review them** before the result is called hand-labelled.
- Debatable articles have `story: null` and are not scored.
- Articles alone in both the labels and the result are not counted. Counting them gives a more
  flattering number that says little: never grouping anything would score 0.88.
- It is one day of news, and a few big stories carry much of the weight.
- **Word overlap alone does nearly as well** (0.859 on test, 0.912 on dev at its best dev
  threshold); meaning alone gives 0.848 and 0.922. The mix is better on both halves, but by less
  than the interval.
- A setting with one closest member and threshold 0.51 scored higher on dev (0.958) after the
  scoring was made stricter. It was not adopted: the gap is within the noise, and joining on a
  single resemblance risks chaining stories together as the volume grows.

Tried and dropped, as neither helped on dev: merging similar stories afterwards, and a separate
signal for shared names. The usual mistake is two incidents of one kind, such as two petrol bomb
attacks in different towns. Big stories with several angles sometimes split.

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
- **No vector database.** Comparing against the whole window in memory is exact and takes about 3
  seconds for a batch against 5,000 articles, far more than the catalog produces. pgvector would
  add an approximate index and an extension to install for no gain at this size.
- **Only English is grouped.** Six catalog outlets are in other languages. The multilingual model
  that was tried did worse on English, and word overlap does not work across languages.
- **Headline changes do not regroup an article.** Its embedding is of the text as first seen.
- **Alembic's autogenerate drops one foreign key when two tables refer to each other** (articles
  and stories). `tests/test_migrations.py` now fails if migrations and models differ.
- The public benchmark for this task (Miranda et al. 2018, arXiv:1809.00540) could not be used: its
  FTP server closed every connection. It would also have been full articles, not feed summaries.
- **Live updates moved from step 4 to step 3**, because the front page needed them.
- **Each open tab holds one live connection.** Over HTTP/1.1 a browser allows six per site, so a
  deployment should serve HTTP/2.
- **Story pictures load from the outlets' own servers**, which therefore see the reader's address
  (no referrer is sent). Only the story page shows one.
- **SvelteKit 3** declares environment variables in `web/src/env.ts`, and `#lib/...` imports need
  the file extension.
- **No email, on purpose.** Nothing to leak and no mail server to run; the cost is that only the
  operator can reset a password (`newsrouter reset-password`).
- **`httpx` has no setting for the network backend**, so the guard replaces the transport's private
  `_pool`. `tests/test_guard.py` fails if an update breaks that.
- **Sending a settings form resets it to the values the page was loaded with**, not the saved ones,
  so the digest form turns that off.
