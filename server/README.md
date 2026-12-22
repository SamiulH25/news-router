# News Router server

Python 3.12, FastAPI, SQLAlchemy, Postgres. Design and plan: [`docs/SPEC.md`](../docs/SPEC.md).

## Run

With Docker, from the folder above: `docker compose up --build`. The API is on
http://localhost:8000 (interactive docs at `/docs`).

Without, using [uv](https://docs.astral.sh/uv/) and any Postgres:

```sh
export NEWSROUTER_DATABASE_URL=postgresql+psycopg://user:password@localhost/news_router
uv run newsrouter migrate   # create or upgrade the schema
uv run newsrouter seed      # add the outlet catalog
uv run newsrouter worker    # start as many as you like; the first start downloads a 70 MB model
uv run newsrouter serve
```

Other settings, all with defaults, are in `newsrouter/config.py`.

## Test

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run python -m eval.run   # accuracy of story grouping, about a minute
```

For the load test, create an empty database, migrate it, start `newsrouter serve` and the site on it,
then run `uv run python -m bench.load DATABASE_URL API_URL WEB_URL`.

Tests start their own temporary Postgres. Set `TEST_DATABASE_URL` to use another one; **its tables
are emptied**.

To change the schema, edit `models.py`, then run
`uv run alembic revision --autogenerate -m "what changed"` and review the result.

## API

| Path | Returns |
|---|---|
| `GET /api/health` | Whether the database answers |
| `GET /api/stats` | Article, source and queue counts, including failing and stale sources |
| `GET /api/sources` | Every source with its polling state |
| `GET /api/live` | Server-sent events when stories change |
| `GET /api/stories?q=&hours=&min_sources=&limit=` | Recent stories, most widely covered first |
| `GET /api/stories/{id}` | One story with its articles, oldest first |
| `GET /api/articles?source_id=&before=&limit=` | Newest first; pass `next_before` back as `before` |
| `GET /api/articles/{id}` | One article with its headline revisions |
| `GET /metrics` | Prometheus metrics |
| `POST /api/signup`, `/api/login`, `/api/logout` | Sessions; send the token as `Authorization: Bearer` |
| `/api/me/...` | Topics, feeds, OPML, digests and preferences of whoever is logged in; see `/docs` |

Do not expose the API to the internet: it trusts the web server's word on who is visiting.
