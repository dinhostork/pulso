"""The deterministic ranking rule and the mix (#135): each rule, on small made-up vectors.

Every test runs with the rule and with the stored model (#139): the model may
change scores, never the mix, the limits or what a reader without signals gets.
"""

import random
from collections import Counter
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from recommendation.application.ranking_model import ranking_model
from recommendation.domain.affinity import KINDS, AffinityParameters, affinities, decay
from recommendation.domain.areas import InterestArea
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.ranking import (
    RULE_WEIGHTS,
    KindWeights,
    Place,
    RankingParameters,
    Reason,
    affinity_order,
    affinity_scores,
    rank,
    ranking_key,
)
from recommendation.domain.signals import (
    LONG_READ_WEIGHT,
    OPEN_WEIGHT,
    STRONG_WEIGHT,
    Candidate,
    Dismissal,
    ReaderSignals,
    StorySignal,
    reading_weight,
)
from semantic.local_embeddings import LocalEmbeddingProvider

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
AREAS = tuple(InterestArea)
DIMENSIONS = 24
#: One axis for each area; the other axes only tell Stories apart.
AREA_MATRIX = np.eye(len(AREAS), DIMENSIONS)
RULE = RankingParameters()
POLITICS, WAR, HEALTH = (
    InterestArea.WORLD_POLITICS,
    InterestArea.WAR_CONFLICT,
    InterestArea.HEALTH,
)


def vector(area, noise=0.12, seed=0):
    values = np.random.default_rng(seed).normal(scale=noise, size=DIMENSIONS)
    values[: len(AREAS)] = 0
    values[AREAS.index(area)] = 1
    return tuple(values)


def candidate(story_id, area=HEALTH, *, hours=None, sources=None, **changes):
    moment = NOW - timedelta(hours=story_id if hours is None else hours)
    values = {
        "story_id": story_id,
        "created_at": moment,
        "published_at": moment,
        "source_ids": (story_id,) if sources is None else sources,
        "vector": vector(area, seed=story_id),
    }
    return Candidate(**(values | changes))


def pool(count=240):
    """Stories of every area in turn, the lowest ID newest."""

    return [candidate(number, AREAS[number % len(AREAS)]) for number in range(1, count + 1)]


def signal(area, *, story_id=9001, kind=ProfileEntryKind.SAVED, weight=STRONG_WEIGHT, days=1.0):
    return StorySignal(kind, story_id, weight, NOW - timedelta(days=days), vector(area, seed=9001))


ARGUMENTS = {"areas": AREA_MATRIX, "now": NOW, "seed": 7}


@pytest.fixture(autouse=True, params=["rule", "model"])
def ranker(request, monkeypatch):
    model = ranking_model(LocalEmbeddingProvider.identity.model_key)
    weights = RULE_WEIGHTS if request.param == "rule" else model.weights
    monkeypatch.setitem(ARGUMENTS, "weights", weights)


def run(candidates, reader, **changes):
    arguments = ARGUMENTS
    return rank(candidates, reader, **(arguments | changes))


def ids(ranking):
    return [card.story_id for card in ranking.cards]


def blocks(items, size=20):
    return [items[start : start + size] for start in range(0, len(items) - size + 1, size)]


def nearest(story_id):
    return AREAS[story_id % len(AREAS)]


def scores(candidates, reader, areas=None):
    found = affinities(candidates, reader, areas, now=NOW, parameters=RULE.affinity)
    return affinity_scores(found, RULE)


CHOSE_HEALTH = ReaderSignals(areas=(HEALTH,))
CHOSE_TWO = ReaderSignals(areas=(HEALTH, POLITICS), stories=(signal(WAR),))


# --- no signals ----------------------------------------------------------------------


def test_no_signals_give_exactly_latest_without_reasons():
    stories = pool(60)
    ranking = run(stories, ReaderSignals())
    assert ids(ranking) == list(range(1, 61))
    assert not ranking.personalized
    assert {(card.reason, card.area) for card in ranking.cards} == {(None, None)}
    assert (ranking.filled, ranking.shortfalls) == ({}, {})


def test_latest_breaks_ties_by_the_higher_id_and_uses_the_creation_time():
    stories = [candidate(1, hours=5), candidate(2, hours=5), candidate(3, hours=9)]
    recent_article = replace(stories[2], published_at=NOW)
    assert ids(run([*stories[:2], recent_article], ReaderSignals())) == [2, 1, 3]


def test_dismissals_and_exposures_alone_hide_but_do_not_personalize():
    reader = ReaderSignals(dismissals=(Dismissal(2, vector(HEALTH)),), exposures={1: 9, 3: 9, 4: 9})
    ranking = run(pool(10), reader)
    assert ids(ranking) == [1, 3, 4, 5, 6, 7, 8, 9, 10]
    assert not ranking.personalized


@pytest.mark.parametrize(
    ("stories", "reader", "areas"),
    [
        (pool(40), CHOSE_HEALTH, None),
        ([replace(item, vector=None) for item in pool(40)], CHOSE_HEALTH, AREA_MATRIX),
        (pool(40), ReaderSignals(stories=(replace(signal(HEALTH), vector=None),)), AREA_MATRIX),
    ],
    ids=["no area vectors", "no candidate vectors", "no signal vector"],
)
def test_signals_that_cannot_be_compared_give_latest(stories, reader, areas):
    ranking = run(stories, reader, areas=areas)
    assert ids(ranking) == list(range(1, 41))
    assert not ranking.personalized


def test_no_candidates_and_no_visible_candidates_give_an_empty_page():
    assert run([], CHOSE_HEALTH).cards == ()
    reader = replace(CHOSE_HEALTH, dismissals=(Dismissal(1, None),))
    assert run([candidate(1)], reader).cards == ()


# --- determinism ---------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_the_input_order_never_changes_the_result(seed):
    stories = pool(120)
    reader = ReaderSignals(
        areas=(HEALTH, POLITICS),
        stories=(
            signal(WAR),
            signal(HEALTH, story_id=9002, kind=ProfileEntryKind.READ, weight=OPEN_WEIGHT),
            signal(POLITICS, story_id=9003, kind=ProfileEntryKind.DISCUSSED),
        ),
        dismissals=(Dismissal(5, vector(WAR)), Dismissal(9100, vector(HEALTH))),
        exposures={7: 3, 8: 1},
    )
    shuffler = random.Random(seed)
    mixed = replace(
        reader,
        areas=tuple(reversed(reader.areas)),
        stories=tuple(shuffler.sample(reader.stories, 3)),
        dismissals=tuple(reversed(reader.dismissals)),
    )
    assert run(shuffler.sample(stories, 120), mixed) == run(stories, reader)


def test_the_seed_changes_only_the_exploration_cards():
    first, second = (run(pool(), CHOSE_TWO, seed=seed, limit=20) for seed in (1, 2))

    def cards(ranking, *, exploring):
        return [card for card in ranking.cards if (card.reason is Reason.EXPLORATION) is exploring]

    assert cards(first, exploring=True) != cards(second, exploring=True)
    assert cards(first, exploring=False) == cards(second, exploring=False)


def test_ranking_leaves_the_global_random_state_alone():
    random.seed(3)
    state = random.getstate()
    run(pool(60), CHOSE_TWO)
    assert random.getstate() == state


# --- affinity ------------------------------------------------------------------------


def test_evidence_order():
    assert STRONG_WEIGHT > LONG_READ_WEIGHT > OPEN_WEIGHT > 0
    assert reading_weight(long_read=True, source_opened=False) == LONG_READ_WEIGHT
    assert reading_weight(long_read=False, source_opened=True) == LONG_READ_WEIGHT
    # A short read is worth an open: it is never evidence against a Story.
    assert reading_weight(long_read=False, source_opened=False) == OPEN_WEIGHT


def test_decay_halves_each_half_life_and_never_rewards_the_future():
    assert decay(np.array([-5.0, 0.0, 30.0, 60.0]), 30) == pytest.approx([1, 1, 0.5, 0.25])


def test_older_evidence_counts_less():
    stories = [candidate(1, HEALTH)]
    fresh = scores(stories, ReaderSignals(stories=(signal(HEALTH, days=0),)))
    old = scores(stories, ReaderSignals(stories=(signal(HEALTH, days=30),)))
    assert fresh[0] > 0
    assert old[0] == pytest.approx(fresh[0] / 2)


def test_affinity_is_the_mean_of_the_two_closest_signals():
    stories = [candidate(1, HEALTH)]
    same, other = signal(HEALTH, days=0), signal(WAR, story_id=9002, days=0)
    far = signal(POLITICS, story_id=9003, days=0)
    two = scores(stories, ReaderSignals(stories=(same, replace(same, story_id=9004))))
    three = scores(stories, ReaderSignals(stories=(same, replace(same, story_id=9004), other, far)))
    assert three == pytest.approx(two)
    one_of_two = scores(stories, ReaderSignals(stories=(same, other)))
    alone = [scores(stories, ReaderSignals(stories=(item,)))[0] for item in (same, other)]
    assert 0 < one_of_two[0] < two[0]
    # `other` is unrelated, so its own negative or zero score is not visible in `alone`.
    assert one_of_two[0] <= (alone[0] + max(alone[1], 0)) / 2 + 1e-9


def test_kinds_that_agree_add_up_and_a_far_kind_never_cancels_a_near_one():
    stories = [candidate(1, HEALTH)]
    saved = signal(HEALTH, days=0)
    read = replace(saved, kind=ProfileEntryKind.READ, story_id=9002)
    against = replace(read, vector=tuple(-value for value in vector(HEALTH)))
    alone = scores(stories, ReaderSignals(stories=(saved,)))
    assert scores(stories, ReaderSignals(stories=(saved, read)))[0] > alone[0]
    assert scores(stories, ReaderSignals(stories=(saved, against))) == pytest.approx(alone)


def test_a_saved_candidate_is_not_similar_to_itself():
    stories = [candidate(1, HEALTH), candidate(2, HEALTH), candidate(3, WAR)]
    itself = StorySignal(ProfileEntryKind.SAVED, 1, STRONG_WEIGHT, NOW, stories[0].vector)
    result = scores(stories, ReaderSignals(stories=(itself,)))
    assert result[0] == 0
    assert result[1] > 0


def test_candidates_are_centred_from_thirty_vectors_on():
    # A direction shared by every Story hides the differences until it is subtracted.
    def shifted(area, seed):
        return tuple(np.array(vector(area, seed=seed)) + 5 * np.eye(DIMENSIONS)[-1])

    def closest_minus_farthest(count):
        stories = [
            replace(item, vector=shifted(nearest(item.story_id), item.story_id))
            for item in pool(count)
        ]
        saved = replace(signal(HEALTH), vector=shifted(HEALTH, 9001))
        found = affinities(
            stories,
            ReaderSignals(stories=(saved,)),
            None,
            now=NOW,
            parameters=AffinityParameters(),
        )
        column = found.by_kind[:, KINDS.index(ProfileEntryKind.SAVED)]
        return column.max() - column.min()

    assert closest_minus_farthest(29) < 0.2
    assert closest_minus_farthest(30) > 0.5


def test_candidates_without_a_vector_do_not_count_towards_thirty():
    stories = [*pool(29), candidate(30, vector=None)]
    with_vectors = affinities(
        stories[:29], CHOSE_HEALTH, AREA_MATRIX, now=NOW, parameters=RULE.affinity
    )
    all_of_them = affinities(stories, CHOSE_HEALTH, AREA_MATRIX, now=NOW, parameters=RULE.affinity)
    assert all_of_them.by_kind[:29] == pytest.approx(with_vectors.by_kind)
    assert not all_of_them.by_kind[29].any()


def test_a_story_without_a_vector_stays_and_can_only_be_recent():
    stories = [replace(item, vector=None) if item.story_id == 1 else item for item in pool(60)]
    ranking = run(stories, CHOSE_HEALTH)
    card = next(card for card in ranking.cards if card.story_id == 1)
    assert card.reason is Reason.RECENT
    assert len(ranking.cards) == 60


# --- dismissals and repeated exposure ------------------------------------------------


def test_a_dismissal_hides_its_story_and_lowers_similar_ones_by_a_bounded_amount():
    stories = pool(80)
    dismissed = next(item for item in stories if nearest(item.story_id) is HEALTH)
    reader = replace(CHOSE_HEALTH, dismissals=(Dismissal(dismissed.story_id, dismissed.vector),))
    before, after = scores(stories, CHOSE_HEALTH, AREA_MATRIX), scores(stories, reader, AREA_MATRIX)
    lost = before - after
    health = np.array([nearest(item.story_id) is HEALTH for item in stories])
    assert lost.max() <= RULE.dismissal_penalty + 1e-9
    assert lost[health].min() > lost[~health].max()
    ranking = run(stories, reader)
    assert dismissed.story_id not in ids(ranking)
    assert len(ranking.cards) == 79


def test_many_dismissals_cost_no_more_than_the_closest_one():
    stories = pool(40)
    many = tuple(Dismissal(9100 + seed, vector(HEALTH, seed=seed)) for seed in range(30))
    lost = scores(stories, CHOSE_HEALTH, AREA_MATRIX) - scores(
        stories, replace(CHOSE_HEALTH, dismissals=many), AREA_MATRIX
    )
    assert lost.max() <= RULE.dismissal_penalty + 1e-9


def reasons(ranking):
    return {card.story_id: card.reason for card in ranking.cards}


def test_a_story_shown_in_three_sessions_is_demoted_and_similar_ones_are_not():
    stories = pool()
    target = ids(run(stories, CHOSE_HEALTH))[0]
    twice = run(stories, replace(CHOSE_HEALTH, exposures={target: 2}))
    assert ids(twice)[0] == target
    demoted = run(stories, replace(CHOSE_HEALTH, exposures={target: 3}))
    assert target not in ids(demoted)[:20]
    assert reasons(demoted).get(target) in (None, Reason.RECENT)
    # The affinity of every other Story is untouched, so they only move up.
    before = [
        card.story_id for card in run(stories, CHOSE_HEALTH, limit=20).cards if card.area is HEALTH
    ]
    after = [card.story_id for card in demoted.cards[:20] if card.area is HEALTH]
    assert after[: len(before) - 1] == before[1:]


@pytest.mark.parametrize(
    ("kind", "weight", "keeps_its_place"),
    [
        (ProfileEntryKind.SAVED, STRONG_WEIGHT, True),
        (ProfileEntryKind.DISCUSSED, STRONG_WEIGHT, True),
        (ProfileEntryKind.READ, LONG_READ_WEIGHT, True),
        (ProfileEntryKind.READ, OPEN_WEIGHT, False),
    ],
)
def test_engagement_stops_the_demotion_but_a_plain_open_does_not(kind, weight, keeps_its_place):
    stories = pool()
    target = ids(run(stories, CHOSE_HEALTH))[0]
    engaged = StorySignal(kind, target, weight, NOW, None)
    reader = replace(CHOSE_HEALTH, stories=(engaged,), exposures={target: 5})
    assert (target in ids(run(stories, reader))[:20]) is keeps_its_place


# --- the mix -------------------------------------------------------------------------


def test_the_block_has_twelve_four_and_four_fixed_places():
    assert Counter(RULE.block) == {Place.AFFINITY: 12, Place.RECENT: 4, Place.EXPLORATION: 4}
    assert RULE.block == "AARAEAARAEAARAEAARAE"


def balanced_reader():
    return ReaderSignals(areas=AREAS[:4])


def test_every_full_block_keeps_the_mix_when_there_are_enough_candidates():
    stories = pool(300)
    ranking = run(stories, balanced_reader(), limit=100)
    assert ranking.personalized
    assert ranking.shortfalls == {}
    assert ranking.filled == {Place.AFFINITY: 60, Place.RECENT: 20, Place.EXPLORATION: 20}
    for block in blocks(ranking.cards):
        places = "".join(
            {Reason.RECENT: "R", Reason.EXPLORATION: "E"}.get(card.reason, "A") for card in block
        )
        assert places == RULE.block


def test_shortfalls_are_filled_and_reported():
    # Eight areas chosen: nothing is left to explore.
    everything = run(pool(80), ReaderSignals(areas=AREAS), limit=40)
    assert len(everything.cards) == 40
    assert everything.shortfalls == {Place.EXPLORATION: 8}
    assert Place.EXPLORATION not in everything.filled
    assert sum(everything.filled.values()) == 40

    # A few Stories of the chosen area: recent ones take the affinity places.
    few = [candidate(n, HEALTH if n <= 3 else AREAS[n % 6]) for n in range(1, 61)]
    ranking = run(few, CHOSE_HEALTH, limit=40)
    assert ranking.shortfalls[Place.AFFINITY] > 0
    assert len(set(ids(ranking))) == 40


@pytest.mark.parametrize("count", [1, 19, 20, 21, 199, 260])
def test_every_visible_candidate_appears_once_up_to_the_limit(count):
    ranking = run(pool(count), CHOSE_TWO)
    assert len(ranking.cards) == min(count, 200)
    assert len(set(ids(ranking))) == len(ranking.cards)


def test_recent_places_follow_the_publication_time():
    ranking = run(pool(), CHOSE_HEALTH, limit=20)
    taken = [card.story_id for card in ranking.cards if card.reason is Reason.RECENT]
    assert taken == sorted(taken)
    assert max(taken) <= 8


def test_exploration_is_outside_the_chosen_areas_and_far_from_the_signals():
    stories = pool()
    reader = ReaderSignals(areas=(HEALTH,), stories=(signal(WAR),))
    explored = {
        nearest(card.story_id)
        for seed in range(20)
        for card in run(stories, reader, seed=seed).cards
        if card.reason is Reason.EXPLORATION
    }
    assert explored
    assert not explored & {HEALTH, WAR}


# --- diversity -----------------------------------------------------------------------


def longest_run(values):
    longest = current = 0
    previous = object()
    for value in values:
        current = current + 1 if value == previous else 1
        longest, previous = max(longest, current), value
    return longest


def test_at_most_two_consecutive_cards_share_an_area():
    ranking = run(pool(300), balanced_reader(), limit=100)
    assert longest_run(nearest(story) for story in ids(ranking)) <= 2


def test_at_most_two_consecutive_cards_share_a_single_source():
    stories = [replace(item, source_ids=(item.story_id % 3,)) for item in pool(300)]
    sources = {item.story_id: item.source_ids for item in stories}
    ranking = run(stories, balanced_reader(), limit=100)
    assert longest_run(sources[story] for story in ids(ranking)) <= 2


def test_the_source_limit_does_not_apply_to_several_sources():
    stories = [replace(item, source_ids=(1, 2)) for item in pool(300)]
    assert ids(run(stories, balanced_reader())) == ids(run(pool(300), balanced_reader()))


def test_the_limits_yield_when_there_is_no_alternative():
    stories = [candidate(number, HEALTH, sources=(1,)) for number in range(1, 41)]
    ranking = run(stories, CHOSE_HEALTH)
    assert len(ranking.cards) == 40
    assert ranking.personalized


def test_one_area_never_holds_more_than_sixty_percent_of_a_block():
    # Fresh Stories of the chosen area would take the recent places as well.
    stories = [candidate(number, HEALTH, hours=1) for number in range(1, 101)]
    stories += [candidate(100 + n, AREAS[n % 6], hours=50) for n in range(1, 101)]
    ranking = run(stories, CHOSE_HEALTH, limit=60)
    for block in blocks(ids(ranking)):
        assert sum(story <= 100 for story in block) == RULE.max_area_cards


@pytest.mark.parametrize(
    ("interests", "at_least"), [(1, 2), (2, 2), (3, 2), (6, 2), (7, 1), (8, 1)]
)
def test_every_interest_gets_its_minimum_in_a_block(interests, at_least):
    chosen = AREAS[:interests]
    stories = []
    for number in range(1, 241):
        area = AREAS[number % len(AREAS)]
        # The first chosen area is much closer to its reference than the others.
        noise = 0.01 if area is chosen[0] else 0.6
        stories.append(candidate(number, area, vector=vector(area, noise, seed=number)))
    ranking = run(stories, ReaderSignals(areas=chosen), limit=20)
    shown = Counter(nearest(story) for story in ids(ranking))
    assert min(shown[area] for area in chosen) >= at_least


def test_strong_signals_make_an_interest_and_a_plain_open_does_not():
    def interests(**changes):
        reader = ReaderSignals(stories=(signal(WAR, **changes),))
        found = affinities(pool(80), reader, AREA_MATRIX, now=NOW, parameters=RULE.affinity)
        return found.interests

    read = ProfileEntryKind.READ
    assert interests() == {WAR}
    assert interests(kind=read, weight=LONG_READ_WEIGHT) == {WAR}
    assert interests(kind=read, weight=OPEN_WEIGHT) == frozenset()


# --- reasons -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        (ProfileEntryKind.SAVED, Reason.SIMILAR_TO_SAVED),
        (ProfileEntryKind.DISCUSSED, Reason.SIMILAR_TO_DISCUSSED),
        (ProfileEntryKind.READ, Reason.SIMILAR_TO_READ),
    ],
)
def test_the_reason_names_the_strongest_kind(kind, reason):
    ranking = run(pool(), ReaderSignals(stories=(signal(HEALTH, kind=kind),)), limit=20)
    assert ranking.cards[0].reason is reason
    assert all(card.area is None for card in ranking.cards)


def test_only_an_area_reason_names_an_area_and_only_a_chosen_one():
    ranking = run(pool(), CHOSE_TWO)
    assert all(card.reason is not None for card in ranking.cards)
    named = {card.area for card in ranking.cards if card.reason is Reason.INTEREST_AREA}
    assert named == {HEALTH, POLITICS}
    assert all(
        card.area is None for card in ranking.cards if card.reason is not Reason.INTEREST_AREA
    )


# --- close enough to be a reason (#160) ------------------------------------------------


def at(story_id, **similarities):
    """A Story with these cosines to the area axes; fewer than 30 are not centred."""

    values = np.zeros(DIMENSIONS)
    for name, similarity in similarities.items():
        values[AREAS.index(InterestArea[name])] = similarity
    values[len(AREAS) + story_id] = np.sqrt(1 - (values**2).sum())
    return candidate(story_id, vector=tuple(values))


def only_reason(story, reader):
    return run([story], reader).cards[0].reason


@pytest.mark.parametrize(("similarity", "reason"), [(0.11, "INTEREST_AREA"), (0.09, "RECENT")])
def test_a_chosen_area_explains_only_a_story_close_to_it(similarity, reason):
    assert only_reason(at(1, HEALTH=similarity), CHOSE_HEALTH) == reason


def test_a_chosen_area_does_not_explain_a_story_nearer_to_another_area():
    story = at(1, HEALTH=0.5, WAR_CONFLICT=0.6)
    assert only_reason(story, CHOSE_HEALTH) is Reason.RECENT
    (card,) = run([story], ReaderSignals(areas=(HEALTH, WAR))).cards
    assert (card.reason, card.area) == (Reason.INTEREST_AREA, WAR)


@pytest.mark.parametrize(("similarity", "similar"), [(0.16, True), (0.14, False)])
@pytest.mark.parametrize(
    ("kind", "weight", "days"),
    [
        (ProfileEntryKind.SAVED, STRONG_WEIGHT, 1),
        # Weight and age lower the score, not the bar.
        (ProfileEntryKind.DISCUSSED, STRONG_WEIGHT, 80),
        (ProfileEntryKind.READ, OPEN_WEIGHT, 25),
    ],
)
def test_a_signal_explains_only_stories_similar_to_it(similarity, similar, kind, weight, days):
    axis = tuple(np.eye(DIMENSIONS)[AREAS.index(HEALTH)])
    reader = ReaderSignals(
        stories=(replace(signal(HEALTH, kind=kind, weight=weight, days=days), vector=axis),)
    )
    expected = Reason(f"SIMILAR_TO_{kind.value}") if similar else Reason.RECENT
    assert only_reason(at(1, HEALTH=similarity), reader) is expected


def test_a_signal_too_far_neither_scores_nor_hides_one_that_matches():
    far, close = at(1, HEALTH=0.05, WAR_CONFLICT=0.9), at(2, HEALTH=0.9)
    axis = tuple(np.eye(DIMENSIONS)[AREAS.index(WAR)])
    saved = ReaderSignals(stories=(replace(signal(WAR), vector=axis),))
    both = replace(saved, areas=(HEALTH,))
    assert only_reason(far, both) is Reason.SIMILAR_TO_SAVED
    assert scores([far], both, AREA_MATRIX) == pytest.approx(scores([far], saved, AREA_MATRIX))
    assert only_reason(close, both) is Reason.INTEREST_AREA


def test_recent_stories_take_the_places_nothing_is_close_enough_for():
    stories = [at(1, HEALTH=0.9), *(at(n, HEALTH=0.05, WAR_CONFLICT=0.04) for n in range(2, 13))]
    ranking = run(stories, CHOSE_HEALTH)
    assert ranking.personalized
    assert [card.story_id for card in ranking.cards if card.area is HEALTH] == [1]
    assert ranking.filled[Place.AFFINITY] == 1
    assert ranking.shortfalls[Place.AFFINITY] >= 6
    assert sorted(ids(ranking)) == list(range(1, 13))


# --- ranking_key ---------------------------------------------------------------------


def changed(value):
    return value[::-1] if isinstance(value, str) else value + 1


def test_the_ranking_key_covers_every_parameter():
    keys = {ranking_key(RULE, "areas"), ranking_key(RULE, "other"), ranking_key(RULE, None)}
    for item in fields(AffinityParameters):
        affinity = replace(RULE.affinity, **{item.name: changed(getattr(RULE.affinity, item.name))})
        keys.add(ranking_key(replace(RULE, affinity=affinity), "areas"))
    names = [item.name for item in fields(RankingParameters) if item.name != "affinity"]
    for name in names:
        keys.add(ranking_key(replace(RULE, **{name: changed(getattr(RULE, name))}), "areas"))
    assert len(keys) == 3 + len(fields(AffinityParameters)) + len(names)
    assert ranking_key(RULE, "areas") == ranking_key(RankingParameters(), "areas")


def test_the_ranking_key_tells_the_model_from_the_rule_and_covers_its_weights():
    keys = [
        ranking_key(RULE, "areas", weights)
        for weights in (None, KindWeights(), KindWeights(read=0.5), KindWeights(area=0.5))
    ]
    assert len(set(keys)) == 4
    assert [key.split(":")[0] for key in keys] == ["rule-v1", *["model-v1"] * 3]


def test_the_weights_of_a_kind_change_its_score_and_the_reason():
    """Both kinds match; the read is closer but counts less."""

    read = signal(HEALTH, kind=ProfileEntryKind.READ, weight=LONG_READ_WEIGHT)
    saved = replace(signal(HEALTH, story_id=9002, days=20), kind=ProfileEntryKind.SAVED)
    reader = ReaderSignals(stories=(read, saved))
    stories = pool(60)
    chosen = {
        weight: {
            card.reason
            for card in run(stories, reader, weights=KindWeights(read=weight)).cards
            if card.reason not in (Reason.RECENT, Reason.EXPLORATION)
        }
        for weight in (0.1, 5.0)
    }
    assert chosen == {0.1: {Reason.SIMILAR_TO_SAVED}, 5.0: {Reason.SIMILAR_TO_READ}}


@pytest.mark.parametrize("weight", ["STRONG_WEIGHT", "LONG_READ_WEIGHT", "OPEN_WEIGHT"])
def test_the_ranking_key_covers_the_evidence_weights(monkeypatch, weight):
    before = ranking_key(RULE, None)
    monkeypatch.setattr(f"recommendation.domain.ranking.{weight}", 0.123)
    assert ranking_key(RULE, None) != before


def test_the_affinity_order_keeps_latest_for_ties_and_only_positive_scores():
    order = affinity_order(
        np.array([0.2, 0.5, 0.0, 0.5, -0.1, 0.9]),
        np.array([False, False, False, False, False, True]),
    )
    assert order == [1, 3, 0]
