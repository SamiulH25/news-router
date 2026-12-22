"""Scores story grouping against labelled articles: `uv run python -m eval.run`."""

import argparse
import json
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

from newsrouter.stories.embedding import embed
from newsrouter.stories.grouping import Doc, embedding_text, group

ARTICLES = Path(__file__).parent / "articles.jsonl"


def article_scores(predicted: list, actual: list) -> list[tuple[float, float] | None]:
    """B-cubed (precision, recall) of each article: how pure is the story it was put in, and how
    much of its true story is there?

    None for articles alone in both. They are most of the news, all count as correct, and would
    push even "never group anything" to 0.88.
    """
    found, true = defaultdict(set), defaultdict(set)
    for i, (p, a) in enumerate(zip(predicted, actual, strict=True)):
        found[p].add(i)
        true[a].add(i)
    scores = []
    for p, a in zip(predicted, actual, strict=True):
        both = len(found[p] & true[a])
        alone = len(found[p]) == len(true[a]) == 1
        scores.append(None if alone else (both / len(found[p]), both / len(true[a])))
    return scores


def summarise(scores: list[tuple[float, float] | None]) -> tuple[float, float, float]:
    """Mean precision, mean recall and their F1."""
    counted = [s for s in scores if s is not None]
    if not counted:
        return 1.0, 1.0, 1.0
    precision, recall = np.mean(counted, axis=0).tolist()
    return precision, recall, 2 * precision * recall / (precision + recall)


def interval(scores: list, actual: list, rounds: int = 1000) -> tuple[float, float]:
    """95% interval for F1, resampling whole stories because their articles are not independent."""
    by_story = defaultdict(list)
    for score, story in zip(scores, actual, strict=True):
        if score is not None:
            by_story[story].append(score)
    stories = list(by_story.values())
    rng = random.Random(0)
    samples = [
        summarise([s for story in rng.choices(stories, k=len(stories)) for s in story])[2]
        for _ in range(rounds)
    ]
    low, high = np.percentile(samples, [2.5, 97.5])
    return float(low), float(high)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min", type=float, help="fail if F1 on the test half is lower")
    args = parser.parse_args()

    rows = [json.loads(line) for line in ARTICLES.open(encoding="utf-8")]
    docs = [
        Doc(
            title=row["title"],
            summary=row["summary"],
            hours=datetime.fromisoformat(row["published_at"]).timestamp() / 3600,
        )
        for row in rows
    ]
    predicted = group(docs, embed([embedding_text(d.title, d.summary) for d in docs])).tolist()

    # `story` is null where the right answer is debatable; those are grouped but not scored.
    keep = [i for i, row in enumerate(rows) if row["story"]]
    actual = [rows[i]["story"] for i in keep]
    grouped = article_scores([predicted[i] for i in keep], actual)
    alone = article_scores(keep, actual)

    print(f"{len(rows)} articles\n{'':22}precision  recall     F1")
    result = {}
    for half in ("dev", "test"):
        picked = [n for n, i in enumerate(keep) if rows[i]["half"] == half]
        for name, scores in (("grouping", grouped), ("no grouping", alone)):
            scores = [scores[n] for n in picked]
            precision, recall, f1 = summarise(scores)
            line = f"{half + ', ' + name:22}{precision:9.3f}{recall:8.3f}{f1:7.3f}"
            if scores and name == "grouping":
                result[half] = f1
                low, high = interval(scores, [actual[n] for n in picked])
                line += f"  (95% interval {low:.2f} to {high:.2f})"
            print(line)
    if args.min is not None and result["test"] < args.min:
        sys.exit(f"F1 {result['test']:.3f} is below {args.min}")


if __name__ == "__main__":
    main()
