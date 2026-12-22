<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.png">
  <img src="docs/images/banner-light.png" alt="News Router. The same story, from every outlet that ran it. A timeline of one story above three outlets' headlines, with the words only one outlet used marked in yellow." width="900">
</picture>

<br>

[![CI](https://github.com/SamiulH25/news-router/actions/workflows/ci.yml/badge.svg?branch=v2)](https://github.com/SamiulH25/news-router/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-172229)
![FastAPI](https://img.shields.io/badge/FastAPI-172229)
![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-172229)
![SvelteKit 3](https://img.shields.io/badge/SvelteKit-3-172229)

**[See it](#see-it)** · **[Run it](#run-it)** · **[How it works](#how-it-works)** · **[Results](#results)** · **[Design notes](docs/SPEC.md)**

</div>

News Router collects articles from 48 outlets in 24 countries and groups the English ones that
report the same event. For every story you can see who had it first, how each outlet put it, and
which words only one of them used.

![Searching for stories, opening one, and reading down its headlines](docs/images/walkthrough.gif)

## See it

### Every story on one timeline

Each row is a story and each mark is an article, all on the same clock. A tight cluster is breaking
news; a long tail is a story that keeps going. The more outlets cover it, the larger the headline.
When new coverage arrives, a button offers it, so nothing moves while you read.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/timeline-dark.png">
  <img src="docs/images/timeline-light.png" alt="Search results listed as rows on a shared 24-hour axis, with the number of outlets beside each headline">
</picture>

### Every headline, side by side

A story page lists the outlets in the order they published. Yellow marks the words no other outlet
used, and if an outlet rewrote its headline, the earlier version is shown under it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/story-dark.png">
  <img src="docs/images/story-light.png" alt="A story page: 11 articles from 10 outlets on a timeline, then each outlet's headline with unusual words marked">
</picture>

### Your topics, on any screen

Reading needs no account. With one, you can keep searches as topics, follow any site with an RSS or
Atom feed, move feeds in and out with OPML, and get a daily digest on the site or on your phone
through [ntfy](https://ntfy.sh).

<table>
  <tr>
    <td width="33%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-timeline-dark.png"><img src="docs/images/phone-timeline-light.png" alt="The timeline on a phone"></picture></td>
    <td width="33%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-story-dark.png"><img src="docs/images/phone-story-light.png" alt="Comparing headlines on a phone"></picture></td>
    <td width="33%"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-topics-dark.png"><img src="docs/images/phone-topics-light.png" alt="Saved topics on a phone"></picture></td>
  </tr>
  <tr>
    <td align="center">Timeline</td>
    <td align="center">Comparison</td>
    <td align="center">Your topics</td>
  </tr>
</table>

<details>
<summary><b>Settings</b></summary>
<br>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/settings-dark.png">
  <img src="docs/images/settings-light.png" alt="The settings page, with saved topics and followed feeds">
</picture>
</details>

## Run it

You need [Docker](https://docs.docker.com/get-docker/). There are no keys to get and nothing to pay
for: the language model is small and runs on your machine.

```sh
git clone -b v2 https://github.com/SamiulH25/news-router.git
cd news-router
docker compose up --build
```

Open http://localhost:3000. The first stories show up after a few minutes.

<details>
<summary><b>Put it on a public server</b></summary>
<br>

Point a domain at the server and open ports 80 and 443. This adds HTTPS:

```sh
DOMAIN=news.example.com SITE_URL=https://news.example.com POSTGRES_PASSWORD=choose-one \
  docker compose -f compose.yml -f compose.public.yml up -d --build
```

| Setting | Does | Default |
|---|---|---|
| `SIGNUPS` | `false` lets people read but not create accounts | `true` |
| `NTFY_URL` | The ntfy server that sends digests to phones | `https://ntfy.sh` |

There is no email, so a forgotten password is reset with
`docker compose exec api newsrouter reset-password NAME`.

</details>

To work on the code, see [`server/`](server/README.md) and [`web/`](web/README.md).

## How it works

```mermaid
flowchart LR
    feeds(["48 feeds"])
    workers["Workers<br>poll, group,<br>write digests"]
    db[("Postgres<br>articles, stories,<br>jobs, search")]
    api["API<br>FastAPI"]
    web["Site<br>SvelteKit"]
    reader(["Reader"])

    feeds --> workers
    workers <-->|"jobs,<br>results"| db
    db -->|"queries"| api
    db -.->|"changes"| api
    api --> web --> reader
    api -.->|"live"| web -.-> reader
```

Postgres is the only service to run besides the app itself. It stores the news, queues the work,
searches the headlines and announces changes. Add workers and they share the jobs.

### From feed to story

```mermaid
flowchart LR
    a["New article:<br>weigh its words,<br>embed its meaning"] --> c["Compare with<br>every story of the<br>last 72 hours"]
    c -->|"close to one"| e["Join that story"]
    c -->|"close to none"| f["Start a story"]
    e --> g["Pick its most<br>typical headline,<br>tell open pages"]
    f --> g
```

Closeness is half shared words (TF-IDF) and half meaning (a small sentence-embedding model), averaged
over the three nearest articles in the story. The comparison is exact and in memory. At this size that takes seconds, so there is no vector database.

### A worker can die at any moment

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Running: a worker claims it, for 90 seconds
    Running --> Done: results and job saved together
    Running --> Queued: failed, try later
    Running --> Queued: worker died, claim ran out
    Running --> Dead: out of attempts
    Done --> [*]
    Dead --> [*]
```

Workers take jobs with `FOR UPDATE SKIP LOCKED`, so they never wait for each other or take the same
one. Each claim has a number: a worker that was only slow, and finds its job was handed on, cannot
save its results a second time. I tested this by killing one of two workers mid-run; the other
picked up all 15 of its jobs and no article was stored twice.

### Strangers can add feeds

- **They cannot reach the private network.** The address is checked at the moment of connecting,
  which covers redirects and DNS that changes its answer.
- **They cannot write the front page.** Added feeds are only shown to their followers and never
  enter the public stories.
- **They cannot block an outlet.** A feed that claims a real article's address first does not keep
  the outlet's own version out.

<details>
<summary><b>What is where</b></summary>
<br>

| Folder | Contents |
|---|---|
| [`server/newsrouter/ingest`](server/newsrouter/ingest) | Fetching, parsing and the network guard |
| [`server/newsrouter/stories`](server/newsrouter/stories) | Grouping, comparing headlines, search |
| [`server/newsrouter/accounts`](server/newsrouter/accounts) | Sessions, topics, feeds, OPML, digests |
| [`server/newsrouter/queue.py`](server/newsrouter/queue.py) | The job queue |
| [`server/eval`](server/eval) | The labelled articles and the grouping score |
| [`server/bench`](server/bench) | The load test |
| [`web/src/routes`](web/src/routes) | The pages |
| [`docs/SPEC.md`](docs/SPEC.md) | Decisions, trade-offs and what did not work |
| [`DESIGN.md`](DESIGN.md) | The rules behind the look |

</details>

## Results

### Grouping

| On stories held out from tuning | Precision | Recall | F1 |
|---|---|---|---|
| **News Router** | 0.86 | 0.89 | **0.88** (95% interval 0.83 to 0.92) |
| Shared words only | | | 0.86 |
| No grouping | 1.00 | 0.28 | 0.44 |

B-cubed scores on 1,164 articles from one day. Two things to know: the correct answers were labelled
by an AI model, not by people, and the language model adds little over shared words. The usual
mistake is joining two similar events, such as two unrelated bills in Congress.

### Speed

| | Without cache | With cache | Half within | 95% within |
|---|---|---|---|---|
| API, front page | 250/s | **4,699/s** | 7 ms | 8 ms |
| API, story | 361/s | **3,702/s** | 7 ms | 9 ms |
| Site, front page | 193/s | **396/s** | 78 ms | 100 ms |
| Site, story page | 353/s | **1,196/s** | 22 ms | 91 ms |

The cache is emptied the moment stories change, so readers do not wait for new coverage. A live
update reached 900 connected readers within 32 ms.

<sub>100,000 made-up articles, 32 clients at once, one API and one site process. Everything,
including the test, ran on one 8-core desktop (Ryzen 7 3700X) with other programs open. The response
times are with the cache, at its best case.</sub>

Both can be repeated: `python -m eval.run` and `python -m bench.load` in [`server/`](server/README.md).

## License

MIT. Headlines and summaries belong to their outlets and link to the original articles.
