from newsrouter.stories.compare import compare_headlines


def unique(*articles):
    return [[p.text for p in h if p.unique] for h in compare_headlines(articles)]


def test_words_only_one_outlet_uses_are_marked_as_phrases():
    assert unique(
        (1, "Bridge collapses in Genoa", None),
        (2, "Genoa bridge collapse kills 30", None),
        (3, "‘Corroded cables’ blamed for Genoa’s bridge collapse", None),
    ) == [[], ["kills 30"], ["Corroded cables", "blamed"]]


def test_a_word_in_another_outlets_summary_is_not_unique():
    assert unique(
        (1, "Bridge falls", "At least 30 dead"),
        (2, "Bridge falls, 30 dead", None),
        (3, "Bridge", None),
    ) == [["falls"][:0], [], []]


def test_hyphens_join_and_filler_is_left_alone():
    assert unique(
        (1, "Here's what a smuggling-row means", None), (2, "Bridge", None), (3, "Tunnel", None)
    )[0] == ["smuggling-row means"]


def test_repeats_by_one_outlet_stay_unique_and_two_outlets_are_too_few():
    assert unique((1, "Mayor resigns", None), (1, "Mayor quits", None), (2, "Bridge", None)) == [
        [],
        [],
        [],
    ]
    assert unique(
        (1, "Mayor out", None), (1, "Mayor gone", None), (2, "Bridge", None), (3, "Bridge", None)
    )[0] == ["Mayor"]


def test_pieces_rebuild_the_headline():
    titles = ["A 🌋 volcano’s “big” day…", "Volcano erupts", "Lava"]
    pieces = compare_headlines([(n, t, None) for n, t in enumerate(titles)])
    assert ["".join(p.text for p in h) for h in pieces] == titles
