"""Finds the words that only one outlet uses for a story."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from newsrouter.stories.words import find_words

# With two outlets nearly every word is "only one outlet's", which says nothing.
MIN_OUTLETS = 3

# Words that are often one outlet's alone without saying anything about its angle.
FILLER = frozenset("here what just amid how why now let know see watch live update".split())


@dataclass(frozen=True, slots=True)
class Piece:
    text: str
    unique: bool


def compare_headlines(articles: Sequence[tuple[int, str, str | None]]) -> list[list[Piece]]:
    """Each (source id, headline, summary) headline cut into pieces.

    A word is unique when no other outlet has it in a headline or summary of the story.
    """
    used_by: dict[str, set[int]] = defaultdict(set)
    for source, title, summary in articles:
        for word, _, _ in find_words(f"{title} {summary or ''}"):
            used_by[word].add(source)
    enough = len({source for source, _, _ in articles}) >= MIN_OUTLETS
    return [_cut(title, used_by, enough) for _, title, _ in articles]


def _cut(title: str, used_by: dict[str, set[int]], enough: bool) -> list[Piece]:
    pieces: list[Piece] = []
    end = 0
    for word, start, stop in find_words(title) if enough else ():
        if len(used_by[word]) > 1 or word in FILLER:
            continue
        gap = title[end:start]
        if pieces and pieces[-1].unique and not gap.strip(" -‑"):
            # Neighbouring unique words read as one phrase.
            pieces[-1] = Piece(pieces[-1].text + title[end:stop], True)
        else:
            if gap:
                pieces.append(Piece(gap, False))
            pieces.append(Piece(title[start:stop], True))
        end = stop
    if title[end:]:
        pieces.append(Piece(title[end:], False))
    return pieces
