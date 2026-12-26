"""The pure profile builder (#138)."""

import random
from datetime import UTC, datetime, timedelta

import pytest

from recommendation.domain.areas import InterestArea
from recommendation.domain.profile_builder import (
    MAX_STORY_SIGNALS,
    ProfileEntries,
    StoryEntry,
    build_entries,
    profile_key,
)
from recommendation.domain.profiles import ProfileEntryKind as Kind

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)


def entry(story_id, *, kind=Kind.SAVED, weight=1.0, days=0.0):
    return StoryEntry(kind, story_id, weight, NOW - timedelta(days=days))


def kept(signals):
    return {(item.kind, item.story_id) for item in build_entries((), signals).stories}


def test_no_signals_give_no_entries():
    assert build_entries((), ()) == ProfileEntries()


def test_areas_keep_the_fixed_order():
    chosen = {InterestArea.HEALTH, InterestArea.WORLD_POLITICS}
    assert build_entries(chosen, ()).areas == (InterestArea.WORLD_POLITICS, InterestArea.HEALTH)


def test_one_story_may_have_one_entry_of_each_kind():
    signals = [entry(1, kind=kind) for kind in (Kind.READ, Kind.DISCUSSED, Kind.SAVED)] * 2
    assert [item.kind for item in build_entries((), signals).stories] == [
        Kind.SAVED,
        Kind.DISCUSSED,
        Kind.READ,
    ]


def test_the_strongest_evidence_of_a_story_wins():
    opened, long_read = (
        entry(1, kind=Kind.READ, weight=0.35),
        entry(1, kind=Kind.READ, weight=0.7, days=10),
    )
    assert build_entries((), [opened, long_read]).stories == (long_read,)


def test_the_strongest_signals_after_ageing_are_kept():
    recent = [entry(number, kind=Kind.READ, weight=0.35) for number in range(MAX_STORY_SIGNALS)]
    # A half-life of 30 days: a save of 40 days still outranks an open of today, one of 60 does not.
    older, oldest = entry(900, days=40), entry(901, days=60)
    result = kept([*recent, older, oldest])
    assert len(result) == MAX_STORY_SIGNALS
    assert (Kind.SAVED, 900) in result and (Kind.SAVED, 901) not in result


@pytest.mark.parametrize("seed", range(5))
def test_neither_the_input_order_nor_the_build_time_changes_the_result(seed):
    source = random.Random(seed)
    signals = [
        entry(
            source.randrange(80),
            kind=source.choice((Kind.SAVED, Kind.DISCUSSED, Kind.READ)),
            weight=source.choice((0.35, 0.7, 1.0)),
            days=source.choice((0, 1, 1, 7, source.random() * 90)),
        )
        for _ in range(200)
    ]
    expected = build_entries((), signals)
    assert len(expected.stories) == MAX_STORY_SIGNALS
    source.shuffle(signals)
    assert build_entries((), signals) == expected
    # Building from its own result changes nothing: the stored form is a fixed point.
    assert build_entries((), expected.stories) == expected


def test_the_key_changes_with_a_window():
    key = profile_key(signal_days=90, reading_days=30)
    assert key == profile_key(reading_days=30, signal_days=90)
    assert key != profile_key(signal_days=60, reading_days=30)
    assert len(key) <= 64
