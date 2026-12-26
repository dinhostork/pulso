"""Integrity of the ranking corpus, its recording and its published figures (#129)."""

import copy
import json
import re

import pytest

from recommendation.evaluation.personas import corpus_vectors
from recommendation.evaluation.ranking_corpus import (
    AREAS,
    CORPUS_PATH,
    PERSONA_KINDS,
    CorpusError,
    read_corpus,
)
from tests.recommendation.ranking_baselines import (
    baseline_precision,
    describe,
    latest,
    precision,
    shuffled,
    single_mean,
)
from tests.recommendation.ranking_metrics import interest_coverage
from tests.recommendation.recorded_embeddings import (
    RECORDING_PATH,
    TOLERANCE,
    corpus_inputs,
    largest_difference,
    record,
    recording_problems,
)

README = (CORPUS_PATH.parent / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def corpus():
    return read_corpus()


@pytest.fixture(scope="module")
def vectors(corpus):
    return corpus_vectors(corpus)


# --- shape ---------------------------------------------------------------------------


def test_every_area_has_the_same_number_of_stories(corpus):
    for name, expected in (("HISTORY", 4), ("CANDIDATE", 11)):
        primary = [s.areas[0] for s in corpus.stories.values() if s.set == name]
        assert {area: primary.count(area) for area in AREAS} == dict.fromkeys(AREAS, expected)


def test_history_is_older_than_every_candidate(corpus):
    oldest = max(story.published_hours_ago for story in corpus.candidates)
    history = [s for s in corpus.stories.values() if s.set == "HISTORY"]
    assert all(story.published_hours_ago > oldest for story in history)


def test_same_entity_stories_cover_different_areas(corpus):
    entities = {}
    for story in corpus.stories.values():
        if story.entity:
            assert story.entity in story.title, story.id
            entities.setdefault(story.entity, set()).add(story.areas[0])
    assert len(entities) >= 3
    assert all(len(areas) >= 3 for areas in entities.values()), entities


def test_near_duplicate_topics_pair_distinct_candidates_of_one_area(corpus):
    topics = {}
    for story in corpus.stories.values():
        if story.topic:
            topics.setdefault(story.topic, []).append(story)
    assert len(topics) >= 4
    for topic, stories in topics.items():
        assert len(stories) == 2, topic
        assert {story.set for story in stories} == {"CANDIDATE"}
        assert len({story.areas[0] for story in stories}) == 1


def test_border_and_misleading_cases_reach_most_areas(corpus):
    for case in ("border_area", "misleading_words"):
        primary = {s.areas[0] for s in corpus.stories.values() if case in s.cases}
        assert len(primary) >= 6, case


# --- personas ------------------------------------------------------------------------


def test_every_persona_kind_is_present_and_the_splits_are_disjoint(corpus):
    assert {persona.kind for persona in corpus.personas} == set(PERSONA_KINDS)
    assert len(corpus.split("CALIBRATION")) == len(corpus.split("HELD_OUT")) == 4
    interests = [
        {persona.interests for persona in corpus.split(split) if persona.interests}
        for split in ("CALIBRATION", "HELD_OUT")
    ]
    assert not interests[0] & interests[1]


def test_persona_kinds_mean_what_they_say(corpus):
    counts = {"one_interest": 1, "two_interests": 2, "three_interests": 3}
    for persona in corpus.personas:
        if persona.kind in counts:
            assert len(persona.interests) == counts[persona.kind]
            assert persona.signals
        elif persona.kind == "areas_only":
            assert persona.areas == persona.interests and not persona.signals
        elif persona.kind == "no_signals":
            assert not (persona.interests or persona.areas or persona.signals)
        else:
            assert len(persona.dismissed) >= 5
        assert set(persona.areas) <= set(persona.interests)


def test_signals_and_dismissals_agree_with_the_interests(corpus):
    for persona in corpus.personas:
        interests = set(persona.interests)
        assert all(interests & set(corpus.stories[s].areas) for s in persona.signal_stories)
        assert not any(interests & set(corpus.stories[s].areas) for s in persona.dismissed)
        for interest in interests - set(persona.areas):
            assert any(interest in corpus.stories[s].areas for s in persona.signal_stories)


def test_one_persona_signals_a_candidate_for_the_self_match_check(corpus):
    """A ranker must not lift a Story because it resembles itself (#135)."""

    candidates = {story.id for story in corpus.candidates}
    matching = [p for p in corpus.personas if p.signal_stories & candidates]
    assert [persona.split for persona in matching] == ["CALIBRATION"]


def test_some_exposure_reaches_the_repetition_limit_and_some_does_not(corpus):
    shown = [count for persona in corpus.personas for count in persona.exposures.values()]
    assert any(count >= 3 for count in shown) and any(count < 3 for count in shown)


# --- schema refusals -----------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda s, p: s.update(vector=[0.1]), id="vector"),
        pytest.param(lambda s, p: s.update(score=0.9), id="ranker-output"),
        pytest.param(lambda s, p: s.update(areas=["GOSSIP"]), id="unknown-area"),
        pytest.param(lambda s, p: s.update(areas=[]), id="no-area"),
        pytest.param(lambda s, p: s.update(areas=[AREAS[0], AREAS[1]]), id="unmarked-border"),
        pytest.param(lambda s, p: s.update(cases=["funny"]), id="unknown-case"),
        pytest.param(lambda s, p: s.update(cases=["near_duplicate"]), id="case-without-topic"),
        pytest.param(lambda s, p: s.update(title=" padded "), id="unnormalized"),
        pytest.param(lambda s, p: s.update(published_hours_ago=0), id="not-past"),
        pytest.param(lambda s, p: s.update(id="treaty-river-pellandra"), id="repeated-id"),
        pytest.param(lambda s, p: p.update(split="TEST"), id="unknown-split"),
        pytest.param(lambda s, p: p.update(weights={}), id="persona-weights"),
        pytest.param(lambda s, p: p["signals"][0].update(story="nowhere"), id="unknown-story"),
        pytest.param(lambda s, p: p["signals"][0].update(kind="POSITION"), id="unknown-signal"),
        pytest.param(lambda s, p: p["signals"][0].update(position="SUPPORT"), id="position-value"),
        pytest.param(lambda s, p: p["signals"][0].update(days_ago=89), id="before-publication"),
        pytest.param(lambda s, p: p["signals"][0].update(evidence="OPENED"), id="evidence-on-save"),
        pytest.param(lambda s, p: p.update(dismissed=["chip-low-power"]), id="dismissed-history"),
        pytest.param(lambda s, p: p.update(exposures={"wildfire-coast": 0}), id="zero-exposure"),
    ],
)
def test_schema_refuses_invalid_records(tmp_path, change):
    document = copy.deepcopy(json.loads(CORPUS_PATH.read_text(encoding="utf-8")))
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    read_corpus(path)
    change(document["stories"][0], document["personas"][0])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(CorpusError):
        read_corpus(path)


# --- recording -----------------------------------------------------------------------


def test_recording_has_exactly_the_corpus_texts():
    document = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    texts = corpus_inputs()
    assert recording_problems(document, texts) == []
    # A text changed alone, or a vector left behind, is noticed.
    changed = [texts[0] + " Edited.", *texts[1:]]
    problems = recording_problems(document, changed)
    assert any("have no vector" in problem for problem in problems)
    assert any("belong to no corpus Story" in problem for problem in problems)


@pytest.mark.local_embedding
def test_recording_matches_the_local_weights():
    """Opt-in: the stored vectors are what the pinned model produces."""

    pytest.importorskip("fastembed")
    stored = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    assert largest_difference(stored, record()) <= TOLERANCE


# --- baselines and README ------------------------------------------------------------


def test_baselines_order_every_candidate_once_and_repeatably(corpus, vectors):
    candidates = {story.id for story in corpus.candidates}
    persona = corpus.persona("ward-and-front")
    for order in (latest(corpus), shuffled(corpus, 1), single_mean(corpus, persona, vectors)):
        assert len(order) == len(candidates) and set(order) == candidates
    assert shuffled(corpus, 1) == shuffled(corpus, 1) != shuffled(corpus, 2)
    hours = [corpus.stories[story].published_hours_ago for story in latest(corpus)]
    assert hours == sorted(hours)
    assert single_mean(corpus, corpus.persona("quiet-chooser"), vectors) == latest(corpus)


def test_a_persona_is_not_scored_on_the_stories_it_already_signalled(corpus):
    persona = corpus.persona("gadget-reader")
    own = next(s.id for s in corpus.candidates if s.id in persona.signal_stories)
    order = latest(corpus)
    order.remove(own)
    assert precision(corpus, persona, [own, *order]) == precision(corpus, persona, order)


def test_readme_counts_match_the_corpus(corpus):
    rows = dict(re.findall(r"^\| `([a-z_]+)` \| (\d+) \|", README, re.MULTILINE))
    assert {name: int(count) for name, count in rows.items()} == corpus.case_counts()


def test_readme_figures_match_the_baselines(corpus, vectors):
    expected = {}
    for persona in corpus.personas:
        if not persona.interests:
            continue
        figures = baseline_precision(corpus, persona, vectors)
        order = single_mean(corpus, persona, vectors)
        coverage = interest_coverage(order, corpus.story_areas, persona.interests)
        expected[persona.id] = tuple(f"{value:.2f}" for value in (*figures.values(), coverage))
    number = r" (\d\.\d\d) \|"
    rows = re.findall(rf"^\| `([a-z-]+)` \| [a-z -]+ \|{number * 4}$", README, re.MULTILINE)
    assert {name: tuple(figures) for name, *figures in rows} == expected


def test_readme_says_the_figures_are_synthetic():
    assert "synthetic" in README.lower()


def test_a_failure_report_names_the_persona_and_ten_titles(corpus):
    persona = corpus.persona("courts-and-cinema")
    lines = describe(corpus, persona, latest(corpus)).splitlines()
    assert lines[0].startswith("courts-and-cinema (two_interests, HELD_OUT)")
    assert len(lines) == 11
    assert corpus.stories[latest(corpus)[0]].title in lines[1]
