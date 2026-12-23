"""Deterministic Opinion grouping and lineage (#92): pure, no database."""

import math
import random
import time

import pytest

from opinions.domain.grouping import (
    DimensionMismatchError,
    DuplicateOpinionError,
    GroupingParameters,
    InvalidLineageError,
    InvalidParametersError,
    InvalidVectorError,
    OpinionVector,
    PreviousPerspective,
    TopicCorrection,
    group_opinions,
)
from opinions.domain.lifecycle import PositionValue

SUPPORT, OPPOSE, PARTIAL, UNDECIDED = (
    PositionValue.SUPPORT,
    PositionValue.OPPOSE,
    PositionValue.PARTIAL,
    PositionValue.UNDECIDED,
)
DIMENSION = 8


def params(
    correction=TopicCorrection.NONE, max_distance=0.1, min_members=3, bound=1000, jaccard=0.5
):
    return GroupingParameters(
        correction=correction,
        max_distance=max_distance,
        min_members=min_members,
        partition_bound=bound,
        lineage_min_jaccard=jaccard,
    )


def axis(index: int, wobble: float = 0.0, other: int = 7) -> tuple[float, ...]:
    """A unit-ish vector along `index`, nudged towards `other` by `wobble`."""

    vector = [0.0] * DIMENSION
    vector[index] = 1.0
    vector[other] += wobble
    return tuple(vector)


def opinion(opinion_id, position, vector, recency=0):
    return OpinionVector(opinion_id, position, vector, recency)


def cluster(first_id, size, position, index, recency=0):
    """`size` near-identical Opinions along axis `index`, IDs from `first_id`."""

    return [
        opinion(first_id + n, position, axis(index, wobble=0.01 * n), recency) for n in range(size)
    ]


def groups(result):
    return [(group.position, sorted(group.member_ids), group.lineage_id) for group in result.groups]


# Grouping ------------------------------------------------------------------


def test_near_identical_opinions_form_one_group_and_distant_ones_stay_unassigned():
    opinions = [*cluster(1, 4, SUPPORT, 0), opinion(10, SUPPORT, axis(3))]
    result = group_opinions(opinions, [], params())

    assert groups(result) == [(SUPPORT, [1, 2, 3, 4], None)]
    support = result.partitions[0]
    assert (support.position, support.grouped, support.unassigned, support.beyond_bound) == (
        SUPPORT,
        4,
        1,
        0,
    )
    assert result.retired_lineage_ids == ()


def test_groups_smaller_than_the_minimum_dissolve():
    result = group_opinions(cluster(1, 2, SUPPORT, 0), [], params())
    assert result.groups == ()
    assert result.partitions[0].unassigned == 2


def test_opinions_of_different_positions_never_share_a_group():
    same_vector = [opinion(n, position, axis(0)) for n, position in enumerate(PositionValue, 1)]
    same_vector += [opinion(n + 10, SUPPORT, axis(0)) for n in range(3)]
    result = group_opinions(same_vector, [], params(max_distance=2.0))

    assert groups(result) == [(SUPPORT, [1, 10, 11, 12], None)]
    for group in result.groups:
        assert {o.position for o in same_vector if o.opinion_id in group.member_ids} == {
            group.position
        }


def test_groups_are_ordered_by_position_then_first_opinion_and_members_by_id():
    opinions = [
        *cluster(20, 3, OPPOSE, 1),
        *cluster(5, 3, SUPPORT, 2),
        *cluster(1, 3, SUPPORT, 0),
        *cluster(40, 3, UNDECIDED, 3),
    ]
    result = group_opinions(opinions, [], params())

    assert [(g.position, g.first_opinion_id) for g in result.groups] == [
        (SUPPORT, 1),
        (SUPPORT, 5),
        (OPPOSE, 20),
        (UNDECIDED, 40),
    ]
    for group in result.groups:
        ids = [member.opinion_id for member in group.members]
        assert ids == sorted(ids)


def test_similarity_is_cosine_to_the_group_centroid():
    result = group_opinions(cluster(1, 3, SUPPORT, 0), [], params())
    (group,) = result.groups
    for member in group.members:
        assert 0.99 < member.similarity <= 1.0 + 1e-12
    # The middle member is the closest to the centroid.
    assert max(group.members, key=lambda m: m.similarity).opinion_id == 2


def test_average_linkage_keeps_a_chain_apart_that_single_linkage_would_join():
    # Five points 0.06 apart on an arc: neighbours are within 0.1 of each
    # other, but the average distance between the halves is not.
    arc = [
        opinion(n + 1, SUPPORT, (math.cos(0.35 * n), math.sin(0.35 * n), 0, 0, 0, 0, 0, 0))
        for n in range(6)
    ]
    result = group_opinions(arc, [], params(max_distance=0.1))
    assert all(len(group.members) < 6 for group in result.groups)


def test_the_partition_bound_keeps_the_most_recent_opinions_and_counts_the_rest():
    # IDs 1-3 are the oldest; 4-7 are newer and all four fit the bound of 4.
    opinions = [
        *[opinion(n, SUPPORT, axis(0, 0.01 * n), recency=n) for n in range(1, 8)],
    ]
    result = group_opinions(opinions, [], params(bound=4))

    assert groups(result) == [(SUPPORT, [4, 5, 6, 7], None)]
    support = result.partitions[0]
    assert (support.grouped, support.unassigned, support.beyond_bound) == (4, 3, 3)


def test_the_bound_breaks_equal_recency_by_the_larger_opinion_id():
    opinions = [opinion(n, SUPPORT, axis(0, 0.01 * n), recency=0) for n in range(1, 6)]
    result = group_opinions(opinions, [], params(bound=3))
    assert groups(result) == [(SUPPORT, [3, 4, 5], None)]


def test_clustering_key_names_every_grouping_parameter():
    key = params(TopicCorrection.STORY_DIRECTION, 0.24, 3, 1000, 0.5).clustering_key
    assert key == (
        "opinion-group-v1;linkage=average;correction=story-direction;"
        "max_distance=0.24;min_members=3;bound=1000"
    )
    assert "0.5" not in key.split("max_distance")[0]  # lineage is not a clustering parameter


def test_an_empty_story_gives_empty_partitions():
    result = group_opinions([], [PreviousPerspective(7, SUPPORT, frozenset({1, 2, 3}))], params())
    assert result.groups == ()
    assert result.retired_lineage_ids == (7,)
    assert [p.position for p in result.partitions] == list(PositionValue)
    assert all(p.grouped == p.unassigned == p.beyond_bound == 0 for p in result.partitions)


@pytest.mark.parametrize("correction", list(TopicCorrection))
def test_every_correction_groups_a_clear_cluster(correction):
    opinions = [
        *cluster(1, 3, SUPPORT, 0),
        *cluster(10, 3, SUPPORT, 1),
        *cluster(20, 3, OPPOSE, 2),
        *cluster(30, 3, OPPOSE, 3),
    ]
    result = group_opinions(opinions, [], params(correction, max_distance=0.2))
    assert [sorted(g.member_ids) for g in result.groups] == [
        [1, 2, 3],
        [10, 11, 12],
        [20, 21, 22],
        [30, 31, 32],
    ]


def test_partition_centring_leaves_a_lone_opinion_without_a_direction():
    # One Opinion is its partition's mean, so centring leaves it no direction:
    # it is at distance 1 from everything and never groups.
    opinions = [opinion(1, UNDECIDED, axis(0)), *cluster(10, 3, SUPPORT, 1)]
    result = group_opinions(opinions, [], params(TopicCorrection.PARTITION_CENTRE, 2.0))
    assert all(1 not in group.member_ids for group in result.groups)


# Determinism ---------------------------------------------------------------


def random_story(seed: int, count: int = 60):
    rng = random.Random(seed)
    centres = [[rng.gauss(0, 1) for _ in range(DIMENSION)] for _ in range(6)]
    positions = list(PositionValue)
    return [
        opinion(
            opinion_id=1000 + n,
            position=positions[n % 4],
            vector=tuple(value + rng.gauss(0, 0.35) for value in centres[n % 6]),
            recency=rng.randrange(5),
        )
        for n in range(count)
    ]


@pytest.mark.parametrize("correction", list(TopicCorrection))
@pytest.mark.parametrize("seed", range(5))
def test_any_input_order_gives_identical_output(correction, seed):
    story = random_story(seed)
    previous = [
        PreviousPerspective(9, SUPPORT, frozenset(o.opinion_id for o in story[:12:4])),
        PreviousPerspective(4, OPPOSE, frozenset(o.opinion_id for o in story[1:13:4])),
    ]
    parameters = params(correction, max_distance=0.35, bound=12)
    expected = group_opinions(story, previous, parameters)
    rng = random.Random(seed)
    for _ in range(5):
        shuffled, shuffled_previous = story[:], previous[:]
        rng.shuffle(shuffled)
        rng.shuffle(shuffled_previous)
        assert group_opinions(shuffled, shuffled_previous, parameters) == expected


def test_duplicate_vectors_tie_break_by_opinion_id():
    # Six identical vectors: every distance ties, and the result is one group.
    opinions = [opinion(n, SUPPORT, axis(0)) for n in (9, 3, 7, 1, 5, 11)]
    result = group_opinions(opinions, [], params(max_distance=1e-9))
    assert groups(result) == [(SUPPORT, [1, 3, 5, 7, 9, 11], None)]


def test_a_thousand_opinion_partition_groups_within_two_seconds():
    rng = random.Random(92)
    centres = [[rng.gauss(0, 1) for _ in range(384)] for _ in range(40)]
    opinions = [
        opinion(n, SUPPORT, tuple(v + rng.gauss(0, 0.6) for v in centres[n % 40]))
        for n in range(1, 1001)
    ]
    started = time.perf_counter()
    result = group_opinions(opinions, [], params(TopicCorrection.STORY_DIRECTION, 0.3))
    assert time.perf_counter() - started < 2.0
    assert result.partitions[0].grouped > 0


# Lineage -------------------------------------------------------------------


def test_adding_one_opinion_to_a_stable_discussion_keeps_every_lineage():
    before = [*cluster(1, 4, SUPPORT, 0), *cluster(10, 3, OPPOSE, 1)]
    first = group_opinions(before, [], params())
    previous = [
        PreviousPerspective(lineage, group.position, group.member_ids)
        for lineage, group in zip((101, 102), first.groups, strict=True)
    ]

    after = group_opinions([*before, opinion(5, SUPPORT, axis(0, 0.005))], previous, params())

    assert groups(after) == [(SUPPORT, [1, 2, 3, 4, 5], 101), (OPPOSE, [10, 11, 12], 102)]
    assert after.retired_lineage_ids == ()


def test_a_split_keeps_the_lineage_for_the_larger_overlap_and_creates_a_new_one():
    opinions = [*cluster(1, 4, SUPPORT, 0), *cluster(10, 3, SUPPORT, 1)]
    previous = [PreviousPerspective(7, SUPPORT, frozenset({1, 2, 3, 4, 10, 11, 12}))]

    result = group_opinions(opinions, previous, params())

    # Jaccard 4/7 keeps lineage 7; 3/7 is below 0.5, so the smaller half is new.
    assert groups(result) == [(SUPPORT, [1, 2, 3, 4], 7), (SUPPORT, [10, 11, 12], None)]
    assert result.retired_lineage_ids == ()


def test_a_merge_keeps_the_lineage_with_the_higher_jaccard_and_retires_the_other():
    opinions = [*cluster(1, 4, SUPPORT, 0), *cluster(10, 3, SUPPORT, 1)]
    previous = [
        PreviousPerspective(8, SUPPORT, frozenset({10, 11, 12})),
        PreviousPerspective(3, SUPPORT, frozenset({1, 2, 3, 4})),
    ]

    result = group_opinions(opinions, previous, params(max_distance=2.0))

    assert groups(result) == [(SUPPORT, [1, 2, 3, 4, 10, 11, 12], 3)]
    assert result.retired_lineage_ids == (8,)


def test_equal_jaccard_goes_to_the_smaller_previous_lineage():
    opinions = [*cluster(1, 3, SUPPORT, 0), *cluster(10, 3, SUPPORT, 1)]
    previous = [
        PreviousPerspective(9, SUPPORT, frozenset({10, 11, 12})),
        PreviousPerspective(4, SUPPORT, frozenset({1, 2, 3})),
    ]
    result = group_opinions(opinions, previous, params(max_distance=2.0))

    assert groups(result) == [(SUPPORT, [1, 2, 3, 10, 11, 12], 4)]
    assert result.retired_lineage_ids == (9,)


def test_equal_jaccard_for_one_lineage_goes_to_the_new_group_with_the_smaller_first_id():
    opinions = [*cluster(10, 3, SUPPORT, 1), *cluster(1, 3, SUPPORT, 0)]
    previous = [PreviousPerspective(5, SUPPORT, frozenset({1, 2, 3, 10, 11, 12}))]
    result = group_opinions(opinions, previous, params())

    assert groups(result) == [(SUPPORT, [1, 2, 3], 5), (SUPPORT, [10, 11, 12], None)]


def test_lineage_never_crosses_positions_and_unclaimed_lineages_retire():
    opinions = cluster(1, 3, OPPOSE, 0)
    previous = [
        PreviousPerspective(2, SUPPORT, frozenset({1, 2, 3})),
        PreviousPerspective(6, PARTIAL, frozenset({20, 21, 22})),
    ]
    result = group_opinions(opinions, previous, params())

    assert groups(result) == [(OPPOSE, [1, 2, 3], None)]
    assert result.retired_lineage_ids == (2, 6)


def test_jaccard_below_the_minimum_starts_a_new_lineage():
    opinions = cluster(1, 4, SUPPORT, 0)
    previous = [PreviousPerspective(3, SUPPORT, frozenset({1, 2, 30, 31, 32}))]
    result = group_opinions(opinions, previous, params())

    # |{1,2}| / |{1,2,3,4,30,31,32}| = 2/7.
    assert groups(result) == [(SUPPORT, [1, 2, 3, 4], None)]
    assert result.retired_lineage_ids == (3,)


# Invalid input -------------------------------------------------------------


@pytest.mark.parametrize(
    ("vector", "error"),
    [
        ((), InvalidVectorError),
        ((0.0, 0.0), InvalidVectorError),
        ((1.0, math.nan), InvalidVectorError),
        ((1.0, math.inf), InvalidVectorError),
    ],
)
def test_invalid_vectors_raise_typed_errors(vector, error):
    with pytest.raises(error):
        group_opinions([opinion(1, SUPPORT, vector)], [], params())


def test_mixed_dimensions_raise():
    with pytest.raises(DimensionMismatchError):
        group_opinions([opinion(1, SUPPORT, (1.0, 0.0)), opinion(2, OPPOSE, (1.0,))], [], params())


def test_a_repeated_opinion_raises():
    with pytest.raises(DuplicateOpinionError):
        group_opinions([opinion(1, SUPPORT, axis(0)), opinion(1, OPPOSE, axis(1))], [], params())


def test_an_unknown_position_raises():
    with pytest.raises(ValueError):
        group_opinions([opinion(1, "SIDEWAYS", axis(0))], [], params())


@pytest.mark.parametrize(
    "previous",
    [
        [
            PreviousPerspective(1, SUPPORT, frozenset({1, 2, 3})),
            PreviousPerspective(1, OPPOSE, frozenset({4, 5, 6})),
        ],
        [
            PreviousPerspective(1, SUPPORT, frozenset({1, 2, 3})),
            PreviousPerspective(2, SUPPORT, frozenset({3, 4, 5})),
        ],
        [PreviousPerspective(1, SUPPORT, frozenset())],
    ],
)
def test_an_inconsistent_previous_generation_raises(previous):
    with pytest.raises(InvalidLineageError):
        group_opinions(cluster(1, 3, SUPPORT, 0), previous, params())


@pytest.mark.parametrize(
    "overrides",
    [
        {"max_distance": -0.1},
        {"max_distance": math.nan},
        {"max_distance": 2.5},
        {"min_members": 1},
        {"bound": 0},
        {"jaccard": 0.0},
        {"jaccard": 1.5},
        {"correction": "none"},
    ],
)
def test_parameters_out_of_range_raise(overrides):
    with pytest.raises(InvalidParametersError):
        params(**overrides)
