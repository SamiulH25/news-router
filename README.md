# News Router

See how the same story was reported by every outlet that ran it: who had it first, how the
headlines differ, and which words only one of them used.

![Stories on a shared time axis, one mark for each article](docs/images/timeline.png)

![The headlines of one story side by side, with words no other outlet used marked](docs/images/comparison.png)

- **Stories, not a feed.** Articles from 48 outlets in 24 countries are collected all day, and the
  English ones about the same event are grouped together.
- **Compare coverage.** Each story lists every headline in the order it was published, marks the
  words only one outlet used, and shows a headline's earlier versions if it was rewritten.
- **Make it yours.** An optional account adds topics, your own RSS and Atom feeds, OPML import and
  export, and a daily digest on the site or your phone through [ntfy](https://ntfy.sh).
- **Yours to run.** No tracking and no paid services. The language model is small and runs locally.

## Run it

With [Docker](https://docs.docker.com/get-docker/):

```sh
docker compose up --build
```

Open http://localhost:3000. The first stories show up after a few minutes.

On a public server with a domain pointing at it, this adds HTTPS:

```sh
DOMAIN=news.example.com SITE_URL=https://news.example.com POSTGRES_PASSWORD=choose-one \
  docker compose -f compose.yml -f compose.public.yml up -d --build
```

Set `SIGNUPS=false` for a demo that visitors can read without creating accounts. There is no email,
so a forgotten password is reset with
`docker compose exec api newsrouter reset-password NAME`.

To work on the code, see [`server/`](server/README.md) and [`web/`](web/README.md).

## How it works

```
             ┌────────────┐       ┌───────────┐      ┌──────────────────────────┐
 browser ──► │ web        │ ────► │ api       │ ───► │ Postgres                 │
         ◄── │ SvelteKit  │ ◄──── │ FastAPI   │ ◄─── │ articles, stories,       │
        live └────────────┘ live  └───────────┘notify│ job queue, search        │
                                                     └──────────────────────────┘
                                                        ▲ claim jobs, store results
                                  ┌─────────────────────┴────┐
 outlets' feeds ────────────────► │ workers (any number)     │
                                  │ poll, group, digest      │
                                  └──────────────────────────┘
```

- **Job queue in Postgres.** Workers claim jobs with `FOR UPDATE SKIP LOCKED` under a lease. A
  crashed worker's jobs go to another, and results commit together with the job, so nothing is
  stored twice.
- **Grouping.** Each new article joins the closest story of the last 72 hours, or starts one.
  Closeness is half shared words weighted by rarity (TF-IDF), half sentence embeddings.
- **Live updates.** A worker's `NOTIFY` clears the API's cached answers and reaches open pages as
  a server-sent event.
- **Feeds from strangers.** Addresses people add are checked at connection time, so redirects and
  changing DNS cannot reach a private network. Added feeds stay private and never enter the public
  stories.

The reasoning, trade-offs and dead ends are in [`docs/SPEC.md`](docs/SPEC.md).

## Results

**Grouping.** On stories held out from tuning, B-cubed F1 is **0.88** (precision 0.86, recall 0.89;
95% interval 0.83 to 0.92), against 0.44 for not grouping at all. Word overlap alone reaches 0.86,
so the language model adds little. The test set is one day of news, 1,164 articles, and was labelled
by an AI model rather than by people. Run it with `python -m eval.run` in `server/`.

**Load.** 100,000 made-up articles, 32 clients at once, one API process and one web process, with
the database and the test itself on the same 8-core desktop (Ryzen 7 3700X), other programs running:

| | Requests per second | Half within | 95% within |
|---|---|---|---|
| API, front page | 4,699 (250 without the cache) | 7 ms | 8 ms |
| API, story | 3,702 (361 without) | 7 ms | 9 ms |
| Site, front page | 396 (193 without) | 78 ms | 100 ms |
| Site, story page | 1,196 (353 without) | 22 ms | 91 ms |

A live update reached all 900 connected visitors within 32 ms. One worker gets through about 1,700
empty jobs a second. Run it with `python -m bench.load` in `server/`.

## License

MIT
