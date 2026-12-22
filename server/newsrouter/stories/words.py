"""Splitting English text into comparable words."""

import re

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
_POSSESSIVE = re.compile(r"'s?$")
_STOP_WORDS = frozenset(
    "a about after against amid an and are as at be been before between but by can could day days "
    "did do does during first for from had has have he her his how in into is it its last may "
    "might more new no not of off on one or our out over people said say says she should than that "
    "the their them these they this those three time to two under up was we week were what when "
    "where who why will with would year years you your".split()
)


def find_words(text: str) -> list[tuple[str, int, int]]:
    """(normalised word, start, end) of every word that carries meaning."""
    found = []
    for match in _WORD.finditer(text.replace("’", "'")):
        word = match.group().lower()
        if len(word) < 2 or word in _STOP_WORDS:
            continue
        word = _POSSESSIVE.sub("", word)
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        found.append((word, match.start(), match.end()))
    return found


def split_words(text: str) -> list[str]:
    return [word for word, _, _ in find_words(text)]
