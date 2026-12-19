"""Opinion grouping and counterpoint metrics on hand-built partitions with known answers (#91)."""

import pytest

from tests.opinions.opinion_corpus import read_corpus
from tests.opinions.opinion_metrics import (
    OpinionLabel,
    evaluate_counterpoints,
    evaluate_grouping,
    majority_group,
    small_groups,
)

S, OPP, U = "SUPPORT", "OPPOSE", "UNDECIDED"


def label(position, group=None, counterpoint=None, story="story"):
    return OpinionLabel(partition=(story, position), group=group, counterpoint_group=counterpoint)


@pytest.fixture
def labels():
    """SUPPORT: a (4) + b (3) + 2 singletons, a partition of 9;
    OPPOSE: c (3) + 1 singleton and UNDECIDED: d (3) + 1 singleton, partitions of 4,
    so c and d are small groups."""

    return {
        **{f"a{n}": label(S, "a", "cost") for n in range(4)},
        **{f"b{n}": label(S, "b") for n in range(3)},
        "s1": label(S),
        "s2": label(S),
        **{f"c{n}": label(OPP, "c", "cost") for n in range(3)},
        "s3": label(OPP),
        **{f"d{n}": label(U, "d") for n in range(3)},
        "s4": label(U),
    }


def perfect(labels):
    return {opinion: item.group for opinion, item in labels.items()}


def test_a_perfect_grouping_scores_one_everywhere(labels):
    report = evaluate_grouping(labels, perfect(labels))
    # a: C(4,2)=6, b: 3, c: 3, d: 3.
    assert report.expected_pair_count == report.predicted_pair_count == 15
    assert (report.precision, report.recall) == (1.0, 1.0)
    assert report.singleton_retention == 1.0
    assert report.small_group_recovery == 1.0
    assert report.minority_retention == 1.0
    assert report.cross_partition_pairs == 0


def test_nothing_assigned_is_precise_but_recalls_nothing(labels):
    report = evaluate_grouping(labels, {})
    assert (report.precision, report.recall) == (1.0, 0.0)
    assert report.singleton_retention == 1.0
    assert report.small_group_recovery == 0.0
    assert report.minority_retention == 0.0
    assert report.small_groups_missed == ("c", "d")
    assert report.minority_groups_missed == ("a", "b", "c", "d")


def test_a_merge_costs_precision_and_a_split_costs_recall(labels):
    merged = perfect(labels) | {f"b{n}": "a" for n in range(3)}
    report = evaluate_grouping(labels, merged)
    # Predicted SUPPORT cluster of 7: 21 pairs, of which 6 + 3 are true.
    assert report.predicted_pair_count == 21 + 3 + 3
    assert report.true_pair_count == 15
    assert report.precision == pytest.approx(15 / 27)
    assert report.recall == 1.0
    # b is outnumbered inside the merged cluster, so it is not retained.
    assert report.minority_groups_missed == ("b",)

    split = perfect(labels) | {"a0": "a-left", "a1": "a-left", "a2": "a-right", "a3": "a-right"}
    report = evaluate_grouping(labels, split)
    assert report.precision == 1.0
    assert report.recall == pytest.approx(11 / 15)
    assert report.minority_groups_missed == ("a",)


def test_assigned_singletons_lower_retention_and_are_named(labels):
    assignment = perfect(labels) | {"s1": "a", "s4": "d"}
    report = evaluate_grouping(labels, assignment)
    assert report.singleton_retention == 0.5
    assert report.singletons_assigned == ("s1", "s4")
    # d gained a stray member, so it is no longer exactly recovered; c still is.
    assert report.small_group_recovery == 0.5
    assert report.small_groups_missed == ("d",)
    # ...but it still holds a strict majority, so the minority is retained.
    assert report.minority_retention == 1.0


def test_pairs_across_partitions_never_count_as_predicted(labels):
    assignment = perfect(labels) | {"c0": "a"}
    report = evaluate_grouping(labels, assignment)
    assert report.cross_partition_pairs == 4
    assert report.predicted_pair_count == 15 - 2
    assert report.precision == 1.0


def test_a_minority_of_four_needs_three_members_in_one_majority_cluster(labels):
    two_and_two = perfect(labels) | {"a0": "x", "a1": "x", "a2": "y", "a3": "y"}
    assert "a" in evaluate_grouping(labels, two_and_two).minority_groups_missed
    three_and_one = perfect(labels) | {"a3": "y"}
    assert "a" not in evaluate_grouping(labels, three_and_one).minority_groups_missed


def test_small_groups_need_a_partition_of_three_to_five():
    found = {
        **{f"d{n}": label(U, "d") for n in range(3)},
        **{f"e{n}": label(S, "e") for n in range(3)},
        **{f"s{n}": label(S) for n in range(3)},
    }
    # d: exactly 3 in a partition of 3; e: 3 in a partition of 6.
    assert small_groups(found) == ("d",)


def test_majority_group_requires_strictly_more_than_half(labels):
    assert majority_group(labels, ["a0", "a1", "b0"]) == "a"
    assert majority_group(labels, ["a0", "b0"]) is None
    assert majority_group(labels, ["s1", "s2", "a0"]) is None
    assert majority_group(labels, []) is None


def test_counterpoint_precision(labels):
    assignment = perfect(labels)
    report = evaluate_counterpoints(labels, assignment, [("a", "c"), ("c", "a"), ("b", "c")])
    assert report.relation_count == 3
    assert report.correct_count == 2
    assert report.precision == pytest.approx(2 / 3)
    assert report.wrong_relations == (("b", "c"),)


def test_counterpoints_need_different_positions_and_majority_ends(labels):
    same_position = {**labels, **{f"e{n}": label(S, "e", "cost") for n in range(3)}}
    assignment = perfect(same_position)
    assert evaluate_counterpoints(same_position, assignment, [("a", "e")]).precision == 0.0

    mixed = perfect(labels) | {"c0": "mix", "s3": "mix"}
    assert evaluate_counterpoints(labels, mixed, [("a", "mix")]).precision == 0.0
    assert evaluate_counterpoints(labels, {}, []).precision == 1.0


def test_the_corpus_itself_scores_perfectly_against_its_own_labels():
    corpus = read_corpus()
    labels = {
        opinion.id: label(
            opinion.position,
            None if opinion.is_singleton else opinion.group,
            opinion.counterpoint_group,
            story=opinion.story,
        )
        for opinion in corpus.opinions
    }
    report = evaluate_grouping(labels, perfect(labels))
    assert (report.precision, report.recall, report.singleton_retention) == (1.0, 1.0, 1.0)
    assert report.small_group_recovery == report.minority_retention == 1.0
    assert set(small_groups(labels)) == set(corpus.small_groups())
