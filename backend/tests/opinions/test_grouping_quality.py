"""Perspective grouping quality gates on the synthetic Opinion corpus (#92).

Replays the recorded local-model vectors (`grouping_calibration`) through
`group_opinions` at the configured defaults. Each gate states the value
measured when the defaults were calibrated and the floor CI enforces; both
are recorded in docs/architecture/opinion-engine.md ("Quality history").
All figures are synthetic, never production accuracy.
"""

import pytest
from django.conf import settings

from opinions.domain.grouping import (
    GroupingParameters,
    PreviousPerspective,
    TopicCorrection,
    group_opinions,
)
from tests.opinions import grouping_calibration as calibration

# (measured at calibration, floor enforced here)
PRECISION = (1.0, 1.0)
RECALL = (0.166, 0.15)
SINGLETON_RETENTION = (1.0, 1.0)
SMALL_GROUP_RECOVERY = (1.0, 1.0)
MINORITY_RETENTION = (0.214, 0.20)


@pytest.fixture(scope="module")
def defaults() -> GroupingParameters:
    return GroupingParameters(
        correction=TopicCorrection(settings.OPINIONS_GROUPING_CORRECTION),
        max_distance=settings.OPINIONS_GROUPING_MAX_DISTANCE,
        min_members=settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS,
        partition_bound=settings.OPINIONS_PARTITION_MAX_OPINIONS,
        lineage_min_jaccard=settings.OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD,
    )


@pytest.fixture(scope="module")
def report(defaults):
    return calibration.score(defaults)


def test_calibration_uses_the_configured_bounds(defaults):
    assert defaults.min_members == calibration.MIN_MEMBERS
    assert defaults.partition_bound == calibration.PARTITION_BOUND
    assert defaults.lineage_min_jaccard == calibration.LINEAGE_MIN_JACCARD
    assert defaults.clustering_key == (
        "opinion-group-v1;linkage=average;correction=none;max_distance=0.24;"
        "min_members=3;bound=1000"
    )


def test_pairwise_precision_and_recall_meet_their_floors(report):
    assert report.cross_partition_pairs == 0, report.describe()
    assert report.precision >= PRECISION[1], report.describe()
    assert report.recall >= RECALL[1], report.describe()


def test_singletons_stay_unassigned(report):
    assert report.singleton_retention >= SINGLETON_RETENTION[1], report.describe()


def test_minority_groups_are_retained(report):
    assert report.minority_retention >= MINORITY_RETENTION[1], report.describe()


def test_small_group_gate_each_small_group_forms_exactly_one_group(defaults, report):
    assert report.small_group_recovery == SMALL_GROUP_RECOVERY[1], report.describe()
    data = calibration.corpus_input()
    assignment = calibration.assignment(defaults)
    for name in data.corpus.small_groups():
        expected = {data.opinion_ids[o.id] for o in data.corpus.groups()[name]}
        clusters = {assignment.get(opinion) for opinion in expected}
        assert len(clusters) == 1 and None not in clusters, name
        (cluster,) = clusters
        assert {o for o, c in assignment.items() if c == cluster} == expected, name


def test_the_defaults_are_the_largest_split_preferring_value_of_the_chosen_correction(defaults):
    # Within the grid, precision stays 1.0 and the gate passes up to this
    # interval; 0.24 is its two-decimal value (see "Quality history").
    found = calibration.best_split_preferring(defaults.correction)
    assert found is not None
    largest, _ = found
    assert defaults.max_distance <= largest
    assert calibration.score(calibration.parameters(defaults.correction, 0.2375)).recall == (
        calibration.score(defaults).recall
    )


def test_partition_centring_fails_the_small_group_gate():
    # Recorded as a known limitation: centring pushes small groups apart.
    assert calibration.best_split_preferring(TopicCorrection.PARTITION_CENTRE) is None


def test_rebuilding_from_nothing_reproduces_the_same_groups(defaults):
    data = calibration.corpus_input()
    for story in data.corpus.stories:
        first = group_opinions(data.story_input(story.id), [], defaults)
        previous = [
            PreviousPerspective(lineage, group.position, group.member_ids)
            for lineage, group in enumerate(first.groups, start=1)
        ]
        again = group_opinions(list(reversed(data.story_input(story.id))), previous, defaults)
        assert [g.member_ids for g in again.groups] == [g.member_ids for g in first.groups]
        assert [g.lineage_id for g in again.groups] == list(range(1, len(first.groups) + 1))
        assert again.retired_lineage_ids == ()


def test_adding_one_opinion_keeps_every_corpus_lineage(defaults):
    data = calibration.corpus_input()
    for story in data.corpus.stories:
        full = data.story_input(story.id)
        for newcomer in full:
            before = [opinion for opinion in full if opinion is not newcomer]
            first = group_opinions(before, [], defaults)
            previous = [
                PreviousPerspective(lineage, group.position, group.member_ids)
                for lineage, group in enumerate(first.groups, start=1)
            ]
            after = group_opinions(full, previous, defaults)
            assert after.retired_lineage_ids == (), (story.id, newcomer.opinion_id)
            assert sorted(g.lineage_id for g in after.groups if g.lineage_id) == list(
                range(1, len(first.groups) + 1)
            ), (story.id, newcomer.opinion_id)
