"""Decides which articles tell the same story. Pure computation; see jobs.py for the database.

Articles are taken oldest first. Each joins the story it resembles most, or starts a new one.
Resemblance mixes shared words, weighted by how rare they are (TF-IDF), with closeness in
meaning (sentence embeddings). A story is judged by the few members most like the article, not by
all of them, because a big story has several angles.

The constants were chosen on the "dev" half of eval/articles.jsonl; docs/SPEC.md has the
comparison. Rerun `python -m eval.run` after changing anything here.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

WORD_WEIGHT = 0.5
THRESHOLD = 0.45
CLOSEST_MEMBERS = 3
WINDOW_HOURS = 72
SUMMARY_CHARS = 300
UNGROUPED = -1

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
_POSSESSIVE = re.compile(r"'s?$")
_STOP_WORDS = frozenset(
    "a about after against amid an and are as at be been before between but by can could day days "
    "did do does during first for from had has have he her his how in into is it its last may "
    "might more new no not of off on one or our out over people said say says she should than that "
    "the their them these they this those three time to two under up was we week were what when "
    "where who why will with would year years you your".split()
)


@dataclass(frozen=True, slots=True)
class Doc:
    title: str
    summary: str | None
    hours: float  # published, as hours since any fixed point
    story: int = UNGROUPED


def embedding_text(title: str, summary: str | None) -> str:
    return f"{title}. {(summary or '')[:SUMMARY_CHARS]}"


def group(docs: Sequence[Doc], embeddings: np.ndarray) -> np.ndarray:
    """Story of every doc. Docs that already have one keep it; new stories get unused numbers.

    Pass the whole time window, not only the new articles: word rarity is measured over `docs`.
    """
    count = len(docs)
    hours = np.array([d.hours for d in docs])
    stories = np.array([d.story for d in docs], dtype=np.int64)
    words = _word_vectors(docs)
    postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for i, vector in enumerate(words):
        for word, weight in vector.items():
            postings[word].append((i, weight))

    # `slot` numbers the stories 0, 1, 2... so per-story figures can live in arrays.
    names, first_slots = np.unique(stories[stories != UNGROUPED], return_inverse=True)
    slot = np.full(count, -1)
    slot[stories != UNGROUPED] = first_slots
    slots = len(names)
    next_name = int(names.max()) + 1 if slots else 0
    newest = np.full(count + slots, -np.inf)
    np.maximum.at(newest, first_slots, hours[stories != UNGROUPED])

    for i in sorted(np.flatnonzero(stories == UNGROUPED), key=lambda i: (hours[i], i)):
        likeness = np.zeros(count)
        for word, weight in words[i].items():
            for j, other in postings[word]:
                likeness[j] += weight * other
        likeness = WORD_WEIGHT * likeness + (1 - WORD_WEIGHT) * (embeddings @ embeddings[i])

        placed = np.flatnonzero(slot >= 0)
        placed = placed[np.abs(hours[i] - newest[slot[placed]]) <= WINDOW_HOURS]
        best = _best_story(slot[placed], likeness[placed])
        if best is None:
            best = slots
            slots += 1
            stories[i] = next_name
            next_name += 1
        else:
            stories[i] = stories[np.argmax(slot == best)]
        slot[i] = best
        newest[best] = max(newest[best], hours[i])
    return stories


def most_central(embeddings: np.ndarray) -> int:
    """The member closest to all others: the one whose headline best stands for the story."""
    return int(np.argmax(embeddings @ embeddings.sum(axis=0)))


def _best_story(slots: np.ndarray, likeness: np.ndarray) -> int | None:
    # A story scoring over the threshold has at least one member over it.
    candidates = np.unique(slots[likeness > THRESHOLD])
    best, best_score = None, THRESHOLD
    for candidate in candidates:
        members = likeness[slots == candidate]
        if len(members) > CLOSEST_MEMBERS:
            members = np.partition(members, -CLOSEST_MEMBERS)[-CLOSEST_MEMBERS:]
        score = members.mean()
        if score > best_score:
            best, best_score = int(candidate), score
    return best


def _word_vectors(docs: Sequence[Doc]) -> list[dict[str, float]]:
    counts = []
    for doc in docs:
        words: Counter[str] = Counter()
        for word in _words(doc.title):
            words[word] += 2
        for word in _words((doc.summary or "")[:SUMMARY_CHARS]):
            words[word] += 1
        counts.append(words)
    seen_in = Counter(word for words in counts for word in words)
    vectors = []
    for words in counts:
        vector = {
            word: (1 + math.log(n)) * math.log((len(docs) + 1) / seen_in[word])
            for word, n in words.items()
        }
        length = math.sqrt(sum(x * x for x in vector.values())) or 1.0
        vectors.append({word: x / length for word, x in vector.items()})
    return vectors


def _words(text: str) -> list[str]:
    words = []
    for word in _WORD.findall(text.lower().replace("’", "'")):
        if len(word) < 2 or word in _STOP_WORDS:
            continue
        word = _POSSESSIVE.sub("", word)
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return words
