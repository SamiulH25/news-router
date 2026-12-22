import numpy as np
import pytest

from eval.run import article_scores, summarise
from newsrouter.stories.grouping import Doc, group, most_central


def unit(*values: float) -> np.ndarray:
    vector = np.array(values, dtype=np.float32)
    return vector / np.linalg.norm(vector)


BRIDGE = "Bridge collapse in Genoa kills dozens"
ELECTION = "Parliament votes to dissolve before spring election"
A, B = unit(1, 0, 0.1), unit(0, 1, 0.1)


def run(*items):
    docs = [Doc(title, None, hours, story) for title, hours, story, _ in items]
    return group(docs, np.array([vector for *_, vector in items])).tolist()


def test_same_event_is_grouped_and_others_are_not():
    first, second, other = run(
        (BRIDGE, 0, -1, A), ("Dozens dead in Genoa bridge collapse", 1, -1, A), (ELECTION, 2, -1, B)
    )
    assert first == second != other


def test_existing_story_numbers_are_kept_and_not_reused():
    assert run(
        (BRIDGE, 0, 70, A),
        (ELECTION, 0, 12, B),
        (BRIDGE, 1, -1, A),
        ("Whale beached", 2, -1, unit(0, 0, 1)),
    ) == [70, 12, 70, 71]


def test_an_old_story_is_not_reopened_but_a_running_one_continues():
    assert run((BRIDGE, 0, 5, A), (BRIDGE, 80, -1, A)) == [5, 6]
    assert run((BRIDGE, 0, 5, A), (BRIDGE, 50, 5, A), (BRIDGE, 100, -1, A)) == [5, 5, 5]


def test_order_of_input_does_not_matter():
    items = [(BRIDGE, 0, -1, A), (ELECTION, 1, -1, B), (BRIDGE, 2, -1, A), (ELECTION, 3, -1, B)]
    a, b, c, d = run(*items)
    d2, c2, b2, a2 = run(*items[::-1])
    assert (a == c, b == d, a != b) == (a2 == c2, b2 == d2, a2 != b2) == (True, True, True)


def test_article_without_usable_words():
    assert run(("???", 0, -1, A), ("!!!", 1, -1, B)) == [0, 1]


def test_most_central_is_not_the_outlier():
    assert most_central(np.array([B, A, unit(1, 0.1, 0.1), A])) != 0


def test_scores():
    actual = ["x", "x", "y", "z"]
    assert summarise(article_scores([1, 1, 2, 3], actual)) == (1, 1, 1)
    precision, recall, _ = summarise(article_scores([1, 2, 3, 4], actual))
    assert (precision, recall) == (1, 0.5)
    precision, recall, _ = summarise(article_scores([1, 1, 1, 1], actual))
    assert (precision, recall) == (pytest.approx((0.5 + 0.5 + 0.25 + 0.25) / 4), 1)
