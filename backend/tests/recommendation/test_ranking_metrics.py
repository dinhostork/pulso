"""Ranking metrics on examples computed by hand (#129)."""

import pytest

from tests.recommendation.ranking_metrics import (
    area_concentration,
    exploration_share,
    interest_coverage,
    precision_at,
    recent_share,
    repeated_exposure_rate,
)

AREAS = {
    "a": ("HEALTH",),
    "b": ("TECHNOLOGY", "HEALTH"),
    "c": ("TECHNOLOGY",),
    "d": ("TECHNOLOGY",),
    "e": ("CULTURE_SPORT",),
}
ORDER = ["a", "b", "c", "d", "e"]


def test_precision_counts_any_area_of_a_story():
    assert precision_at(ORDER, AREAS, {"HEALTH"}, k=4) == 2 / 4
    assert precision_at(ORDER, AREAS, {"HEALTH"}, k=1) == 1.0
    assert precision_at(ORDER, AREAS, {"HEALTH", "TECHNOLOGY"}, k=5) == 4 / 5
    # Fewer Stories than k: the share of those that exist.
    assert precision_at(ORDER, AREAS, {"HEALTH"}, k=10) == 2 / 5
    with pytest.raises(ValueError):
        precision_at(ORDER, AREAS, set())


def test_coverage_is_the_share_of_interests_present():
    interests = {"HEALTH", "CULTURE_SPORT", "WAR_CONFLICT"}
    assert interest_coverage(ORDER, AREAS, interests, k=5) == 2 / 3
    assert interest_coverage(ORDER, AREAS, interests, k=4) == 1 / 3
    assert interest_coverage(ORDER, AREAS, set()) == 1.0


def test_concentration_uses_the_primary_area():
    assert area_concentration(ORDER, AREAS, k=5) == 3 / 5
    assert area_concentration(ORDER, AREAS, k=2) == 1 / 2


def test_exploration_is_what_precision_leaves_out():
    assert exploration_share(ORDER, AREAS, {"HEALTH"}, k=4) == 2 / 4
    assert exploration_share(ORDER, AREAS, set(), k=5) == 1.0


def test_recent_share_includes_the_limit():
    hours = {"a": 1, "b": 24, "c": 24.5, "d": 90, "e": 3}
    assert recent_share(ORDER, hours, k=5) == 3 / 5
    assert recent_share(ORDER, hours, k=5, hours=2) == 1 / 5


def test_repetition_needs_the_limit_and_no_engagement():
    exposures = {"a": 3, "b": 2, "c": 7, "d": 5}
    assert repeated_exposure_rate(ORDER, exposures, engaged=(), k=5) == 3 / 5
    assert repeated_exposure_rate(ORDER, exposures, engaged={"c"}, k=5) == 2 / 5
    assert repeated_exposure_rate(ORDER, exposures, engaged=(), k=2) == 1 / 2


def test_an_empty_order_scores_zero_and_a_repeated_story_is_refused():
    assert precision_at([], AREAS, {"HEALTH"}) == 0.0
    assert area_concentration([], AREAS) == exploration_share([], AREAS, {"HEALTH"}) == 0.0
    assert recent_share([], {}) == repeated_exposure_rate([], {}, ()) == 0.0
    with pytest.raises(ValueError):
        precision_at(["a", "a"], AREAS, {"HEALTH"})
    with pytest.raises(ValueError):
        precision_at(ORDER, AREAS, {"HEALTH"}, k=0)
