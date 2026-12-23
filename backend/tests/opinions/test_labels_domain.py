"""Key-term labels (#95): which terms qualify, how they rank, and determinism."""

import random
from collections import Counter
from time import monotonic

import pytest

from opinions.domain.labels import KeyTermLabeler, opinion_terms

labeler = KeyTermLabeler()


def label(members, others=()):
    """The label of one Perspective holding `members`, in a Story that also has `others`."""

    bodies = dict(enumerate([*members, *others], start=1))
    return labeler.label([range(1, len(members) + 1)], bodies)[0]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            "Wind FARMS cut bills",
            {"wind", "farms", "cut", "bills"} | {"wind farms", "farms cut", "cut bills"},
        ),
        # No bigram across punctuation, a line break or a stop word.
        ("Parks, schools", {"parks", "schools"}),
        ("Parks\nschools", {"parks", "schools"}),
        ("Parks \u2013 schools", {"parks", "schools"}),
        ("cost of living", {"cost", "living"}),
        # A hyphen joins a compound.
        ("car-free", {"car", "free", "car free"}),
        # Apostrophes, straight or curly, never leave fragments behind.
        ("the council's budget", {"council", "budget", "council budget"}),
        ("the council\u2019s budget", {"council", "budget", "council budget"}),
        ("they don't, we can\u2019t, drivers'll", {"drivers"}),
        ("O'Brien", {"brien", "o brien"}),
        # Letters are counted: at least three, so no number stands alone.
        ("2030 is 1 km", set()),
        ("2030 target", {"target", "2030 target"}),
        # Composed and decomposed accents are one token.
        ("cafe\u0301", {"caf\u00e9"}),
        ("CAF\u00c9", {"caf\u00e9"}),
        # Too long to show.
        ("x" * 41, set()),
        ("x" * 40, {"x" * 40}),
        ("snake_case", {"snake", "case"}),
        ("!!! ...", set()),
    ],
)
def test_opinion_terms(body, expected):
    assert opinion_terms(body) == expected


def test_a_term_used_by_one_member_never_enters_a_label():
    assert label(["Buses pollute gravely", "Buses pollute", "Buses pollute, zanily"]) == ()
    terms = label(["Buses rattle past schools", "Schools hear buses", "Buses wake schools zanily"])
    assert terms == ("buses", "schools")


def test_repeating_a_word_gives_it_no_weight():
    members = ["Parks need trees", "Trees shade parks", "More benches"]
    repeated = ["Parks need trees trees trees trees", *members[1:]]
    assert label(members) == label(repeated) == ("parks", "trees")
    assert "benches" not in label([*members[:2], "benches " * 30])


def test_fewer_than_two_terms_give_no_label():
    assert label(["Buses pollute", "Late buses", "Slow buses"]) == ()
    assert label(["One", "Two", "Three"]) == ()
    assert labeler.label([], {1: "Buses pollute"}) == ()


def test_ties_are_alphabetical_and_the_label_is_bounded():
    members = ["zebra, apple, mango, fig, pear, quince"] * 3
    assert label(members) == ("apple", "fig", "mango", "pear")


def test_a_term_common_in_the_whole_story_ranks_below_a_distinctive_one():
    members = ["Bills, turbines"] * 3
    assert label(members) == ("bills", "turbines")
    assert label(members, ["Bills will rise"] * 5) == ("turbines", "bills")


def test_a_bigram_replaces_words_that_never_appear_without_it():
    members = ["The wind farm hurts seabirds", "A wind farm, near seabirds", "That wind farm"]
    assert label(members) == ("wind farm", "seabirds")


def test_a_word_shared_by_more_members_than_its_bigram_is_kept_instead():
    members = ["Old town streets", "Old town lanes", "Old, charming streets", "Old lanes"]
    terms = label(members)
    assert "old" in terms and "old town" not in terms


def test_the_label_follows_its_own_members_only_deterministically():
    before = ["Buses pollute air", "Buses pollute lungs", "Air and lungs"]
    after = [*before[:2], "Trams pollute air"]
    assert label(before) != label(after)
    assert label(after) == label(after)


STEMS = ("bus", "tram", "school", "harbour", "tax", "park", "bridge", "noise", "2030", "of", "the")


def random_story(seed):
    source = random.Random(seed)
    words = [f"{stem}{suffix}" for stem in STEMS for suffix in ("", "s", "'s", "-free", ",")]
    bodies = {
        number: " ".join(source.choices(words, k=source.randint(1, 25)))
        for number in range(1, source.randint(12, 60))
    }
    ids = source.sample(sorted(bodies), len(bodies))
    size = source.randint(3, 9)
    perspectives = [ids[start : start + size] for start in range(0, len(ids) - size, size)]
    return bodies, perspectives[: source.randint(1, 5)]


@pytest.mark.parametrize("seed", range(150))
def test_random_stories_keep_every_rule_and_ignore_input_order(seed):
    bodies, perspectives = random_story(seed)
    labels = labeler.label(perspectives, bodies)
    assert len(labels) == len(perspectives)
    for members, terms in zip(perspectives, labels, strict=True):
        uses = Counter(term for member in members for term in opinion_terms(bodies[member]))
        assert len(terms) in (0, 2, 3, 4) and len(set(terms)) == len(terms)
        for term in terms:
            assert uses[term] >= 2
            assert len(term) <= 40 and sum(char.isalpha() for char in term) >= 3
            assert not any(set(term.split()) < set(other.split()) for other in terms)
    shuffled = list(bodies.items())
    random.Random(seed + 1).shuffle(shuffled)
    assert labeler.label([m[::-1] for m in perspectives], dict(shuffled)) == labels


def test_a_thousand_opinions_are_labelled_within_a_second():
    source = random.Random(95)
    words = [f"word{chr(97 + n % 26)}{chr(97 + n // 26)}" for n in range(600)]
    # 500 characters each, the longest body allowed.
    bodies = {n: " ".join(source.choices(words, k=71))[:500] for n in range(1000)}
    perspectives = [range(start, start + 3) for start in range(0, 999, 3)]
    started = monotonic()
    assert len(labeler.label(perspectives, bodies)) == 333
    assert monotonic() - started < 1
