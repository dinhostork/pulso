"""Largest-remainder Pulse percentages (#87): table-tested, pure."""

import random

import pytest

from opinions.domain.lifecycle import PositionValue
from opinions.domain.pulse import PULSE_ORDER, pulse_distribution

SUPPORT, OPPOSE, PARTIAL, UNDECIDED = PULSE_ORDER


def percents(counts, minimum=10):
    distribution = pulse_distribution(
        dict(zip(PULSE_ORDER, counts, strict=True)), min_participants=minimum
    )
    return [entry.percent for entry in distribution.entries]


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        ((10, 7, 4, 2), [44, 30, 17, 9]),  # contracts/opinion-engine/pulse.json
        ((6, 3, 2, 1), [50, 25, 17, 8]),  # contracts/opinion-engine/pulse-updating.json
        ((10, 0, 0, 0), [100, 0, 0, 0]),
        ((5, 5, 0, 0), [50, 50, 0, 0]),
        ((4, 3, 2, 1), [40, 30, 20, 10]),
        ((1, 1, 1, 0), [34, 33, 33, 0]),  # tie: SUPPORT takes the remaining point
        ((0, 1, 1, 1), [0, 34, 33, 33]),  # tie: OPPOSE before PARTIAL and UNDECIDED
        ((1, 1, 1, 1), [25, 25, 25, 25]),
        ((3, 3, 3, 0), [34, 33, 33, 0]),
        ((1, 2, 2, 2), [14, 29, 29, 28]),  # three equal 28.57s: OPPOSE, PARTIAL get the points
        ((998, 1, 1, 0), [100, 0, 0, 0]),  # 99.8 rounds up; 0.1s lose to the larger remainder
        ((333, 333, 333, 1), [34, 33, 33, 0]),
    ],
)
def test_percentages_follow_largest_remainder_with_fixed_tie_order(counts, expected):
    assert percents(counts, minimum=1) == expected
    assert sum(expected) == 100


@pytest.mark.parametrize("counts", [(0, 0, 0, 0), (1, 0, 0, 0), (4, 2, 1, 0), (3, 3, 2, 1)])
def test_percentages_are_null_below_the_minimum_or_with_nobody(counts):
    distribution = pulse_distribution(
        dict(zip(PULSE_ORDER, counts, strict=True)), min_participants=10
    )
    assert distribution.participant_count == sum(counts)
    assert distribution.percentages_shown is False
    assert [entry.percent for entry in distribution.entries] == [None] * 4
    assert [entry.count for entry in distribution.entries] == list(counts)


def test_zero_participants_never_show_percentages_even_with_no_minimum():
    distribution = pulse_distribution({}, min_participants=0)
    assert distribution.participant_count == 0 and distribution.percentages_shown is False


def test_exactly_the_minimum_shows_percentages():
    assert percents((4, 3, 2, 1), minimum=10) == [40, 30, 20, 10]


def test_entries_are_always_four_in_fixed_order_and_missing_values_count_zero():
    distribution = pulse_distribution({PositionValue.PARTIAL: 12}, min_participants=10)
    assert [(e.position, e.count, e.percent) for e in distribution.entries] == [
        (SUPPORT, 0, 0),
        (OPPOSE, 0, 0),
        (PARTIAL, 12, 100),
        (UNDECIDED, 0, 0),
    ]


def test_negative_counts_are_rejected():
    with pytest.raises(ValueError):
        pulse_distribution({PositionValue.SUPPORT: -1}, min_participants=1)


def test_random_distributions_sum_to_100_and_stay_within_one_point():
    generator = random.Random(87)
    for _ in range(2000):
        counts = [generator.randrange(0, 60) for _ in PULSE_ORDER]
        total = sum(counts)
        if total < 10:
            continue
        result = percents(counts)
        assert sum(result) == 100
        for count, percent in zip(counts, result, strict=True):
            assert count * 100 // total <= percent <= count * 100 // total + 1
