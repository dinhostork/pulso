"""Counterpoint links (#96): allowed positions, mutual choice, ties and determinism."""

import math
import random

import pytest

from opinions.domain.counterpoints import (
    Candidate,
    best_target,
    centroid_similarities,
    counterpoint_key,
    link_counterpoints,
)
from opinions.domain.lifecycle import PositionValue

SUPPORT, OPPOSE, PARTIAL, UNDECIDED = PositionValue


def at(position, degrees, lineage_id=None):
    """A candidate whose centroid points `degrees` round the unit circle."""

    angle = math.radians(degrees)
    return Candidate(position, (math.cos(angle), math.sin(angle)), lineage_id)


def links(*candidates, minimum=0.5):
    return {(x.source, x.target) for x in link_counterpoints(candidates, minimum)}


@pytest.mark.parametrize(
    ("left", "right", "linked"),
    [
        (SUPPORT, OPPOSE, True),
        (SUPPORT, PARTIAL, True),
        (OPPOSE, PARTIAL, True),
        (SUPPORT, SUPPORT, False),
        (OPPOSE, OPPOSE, False),
        (PARTIAL, PARTIAL, False),
        *((UNDECIDED, position, False) for position in PositionValue),
    ],
)
def test_only_allowed_positions_are_linked_and_in_both_directions(left, right, linked):
    assert links(at(left, 0), at(right, 0)) == ({(0, 1), (1, 0)} if linked else set())


def test_the_minimum_is_inclusive_and_no_pair_is_forced():
    pair = at(SUPPORT, 0), at(OPPOSE, 40)
    similarity = centroid_similarities(pair)[0, 1]
    assert links(*pair, minimum=similarity) == {(0, 1), (1, 0)}
    assert links(*pair, minimum=math.nextafter(similarity, 1)) == set()
    assert links(at(SUPPORT, 0)) == set() and links() == set()
    (first, second) = link_counterpoints(pair, 0.5)
    assert first.similarity == second.similarity == similarity


def test_the_opposite_position_is_preferred_to_a_closer_partial():
    support, oppose, partial = at(SUPPORT, 0), at(OPPOSE, 30), at(PARTIAL, 5)
    assert links(support, oppose, partial) == {(0, 1), (1, 0)}
    # An opposite view that is not similar enough does not stand in the way.
    assert links(support, oppose, partial, minimum=0.95) == {(0, 2), (2, 0)}


def test_partial_takes_the_closer_of_support_and_oppose():
    assert links(at(PARTIAL, 0), at(SUPPORT, 80), at(OPPOSE, 10), minimum=0.9) == {(0, 2), (2, 0)}


def test_a_choice_that_is_not_returned_gives_no_link():
    # Both supporters choose the opponent, which chooses the closer one.
    near, far, oppose = at(SUPPORT, 10), at(SUPPORT, 30), at(OPPOSE, 0)
    assert links(near, far, oppose) == {(0, 2), (2, 0)}
    similarity = centroid_similarities([near, far, oppose])
    assert best_target(1, [near, far, oppose], similarity, 0.5) == 2


def test_ties_go_to_the_lower_lineage_then_to_new_lineages_in_order():
    support = at(SUPPORT, 0, 1)
    assert links(support, at(OPPOSE, 0, 9), at(OPPOSE, 0, 4)) == {(0, 2), (2, 0)}
    assert links(support, at(OPPOSE, 0), at(OPPOSE, 0, 4)) == {(0, 2), (2, 0)}
    assert links(support, at(OPPOSE, 0), at(OPPOSE, 0)) == {(0, 1), (1, 0)}


@pytest.mark.parametrize("seed", range(100))
def test_random_generations_keep_every_rule_in_any_order(seed):
    source = random.Random(seed)
    candidates = [
        # Few distinct angles, so ties are common.
        at(source.choice(list(PositionValue)), source.randrange(0, 90, 10), lineage)
        for lineage in range(1, source.randint(3, 20))
    ]
    minimum = source.choice([0.5, 0.8, 0.95])
    found = link_counterpoints(candidates, minimum)
    ends = {(x.source, x.target) for x in found}
    assert len({x.source for x in found}) == len(found)
    assert {(target, start) for start, target in ends} == ends
    for link in found:
        positions = {candidates[link.source].position, candidates[link.target].position}
        assert len(positions) == 2 and UNDECIDED not in positions
        assert link.similarity >= minimum
    shuffled = source.sample(candidates, len(candidates))
    assert {
        (shuffled[x.source].lineage_id, shuffled[x.target].lineage_id)
        for x in link_counterpoints(shuffled, minimum)
    } == {(candidates[a].lineage_id, candidates[b].lineage_id) for a, b in ends}


def test_the_key_names_the_rule_and_its_minimum():
    assert counterpoint_key(0.84) == "counterpoint=mutual-centroid@1;min_similarity=0.84"
    for invalid in (1.01, -1.01, math.nan, math.inf):
        with pytest.raises(ValueError):
            counterpoint_key(invalid)
