"""Interest areas (#133): recorded vectors, the pure comparison and corpus quality."""

import json
import logging
import re

import numpy as np
import pytest

from recommendation.application import area_vectors as module
from recommendation.application.area_vectors import (
    TOLERANCE,
    VECTORS_PATH,
    area_phrases,
    area_vectors,
    areas_key,
    largest_difference,
    recorded_entry,
)
from recommendation.domain.area_affinity import area_similarities, unit_mean
from recommendation.domain.areas import InterestArea
from semantic.deterministic_embeddings import DeterministicEmbeddingProvider
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.vectors import decode_vector
from tests.recommendation.area_evaluation import (
    area_order,
    margin_line,
    placements,
    readme_table,
)
from tests.recommendation.ranking_baselines import precision
from tests.recommendation.ranking_corpus import AREAS, CORPUS_PATH, read_corpus
from tests.recommendation.recorded_embeddings import corpus_vectors

MODEL = LocalEmbeddingProvider.identity
README = (CORPUS_PATH.parent / "README.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def corpus():
    return read_corpus()


@pytest.fixture(scope="module")
def vectors(corpus):
    return corpus_vectors(corpus)


@pytest.fixture
def fresh_cache():
    area_vectors.cache_clear()
    yield
    area_vectors.cache_clear()


# --- recorded files ------------------------------------------------------------------


def test_every_area_has_several_distinct_neutral_phrases():
    phrases = area_phrases()
    assert tuple(phrases) == AREAS == tuple(InterestArea)
    texts = [text for group in phrases.values() for text in group]
    assert all(len(group) >= 3 for group in phrases.values())
    assert len(set(texts)) == len(texts)
    for text in texts:
        # Only the first word has a capital, so no party, person, country or
        # publisher can be named. Neutral wording still needs a human review.
        assert re.fullmatch(r"[A-Z][a-z]*(?:[ ,]+[a-z]+)*", text), text


def test_recorded_vectors_match_the_phrases_and_the_model():
    recorded = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))
    assert recorded[MODEL.model_key]["areas_key"] == areas_key(MODEL.model_key, area_phrases())
    for entry in recorded.values():
        assert set(entry) == {"areas_key", "vectors"}
        assert set(entry["vectors"]) == set(AREAS)
    loaded = area_vectors(MODEL.model_key)
    assert loaded.matrix.shape == (len(AREAS), MODEL.dimension)
    assert np.allclose(np.linalg.norm(loaded.matrix, axis=1), 1)
    assert not loaded.matrix.flags.writeable
    for row, area in zip(loaded.matrix, AREAS, strict=True):
        assert tuple(row) == decode_vector(recorded[MODEL.model_key]["vectors"][area])


def test_the_key_changes_with_a_phrase_or_the_model():
    phrases = area_phrases()
    changed = phrases | {"HEALTH": (*phrases["HEALTH"], "Another phrase")}
    keys = {areas_key("a", phrases), areas_key("b", phrases), areas_key("a", changed)}
    assert len(keys) == 3
    assert areas_key("a", phrases) == areas_key("a", dict(phrases))


@pytest.mark.parametrize("outcome", ["missing", "outdated"])
def test_a_model_without_matching_vectors_warns_once_and_has_no_areas(
    fresh_cache, monkeypatch, caplog, outcome
):
    model_key = DeterministicEmbeddingProvider().identity.model_key
    if outcome == "outdated":
        model_key = MODEL.model_key
        changed = area_phrases() | {"HEALTH": ("Another phrase",)}
        monkeypatch.setattr(module, "area_phrases", lambda: changed)
    logger = logging.getLogger("pulso.recommendation.areas")
    logger.addHandler(caplog.handler)
    try:
        assert area_vectors(model_key) is None
        assert area_vectors(model_key) is None
    finally:
        logger.removeHandler(caplog.handler)
    records = {id(r): r for r in caplog.records if r.name == logger.name}.values()
    assert [(r.levelname, r.outcome, r.model_key) for r in records] == [
        ("WARNING", outcome, model_key)
    ]


@pytest.mark.local_embedding
def test_recorded_vectors_match_the_local_weights():
    """Opt-in: the stored vectors are what the pinned model produces."""

    pytest.importorskip("fastembed")
    stored = json.loads(VECTORS_PATH.read_text(encoding="utf-8"))[MODEL.model_key]
    assert largest_difference(stored, recorded_entry(LocalEmbeddingProvider())) <= TOLERANCE


# --- the pure comparison -------------------------------------------------------------


def test_similarities_are_cosines_and_ignore_length():
    areas = np.array([[1.0, 0.0], [0.0, 2.0]])
    result = area_similarities(np.array([[3.0, 0.0], [1.0, 1.0]]), areas)
    assert np.allclose(result, [[1, 0], [2**-0.5, 2**-0.5]])


def test_centring_removes_the_direction_all_stories_share():
    shared = np.array([10.0, 0.0, 0.0])
    stories = shared + np.array([[0, 1, 0], [0, 0, 1], [0, -1, 0], [0, 0, -1]], dtype=float)
    areas = shared + np.array([[0, 2, 0], [0, 0, 2]], dtype=float)
    assert area_similarities(stories, areas).min() > 0.95
    centred = area_similarities(stories, areas, unit_mean(stories))
    assert centred[0, 0] > 0.9 > 0.2 > centred[0, 1]
    assert centred[2, 0] < 0


def test_a_story_equal_to_the_mean_has_no_nearest_area():
    story = np.array([[1.0, 0.0]])
    assert area_similarities(story, np.array([[0.0, 1.0]]), unit_mean(story)).tolist() == [[0.0]]


def test_result_is_deterministic_and_follows_the_input_order(corpus, vectors):
    rows = np.array([vectors[story.id] for story in corpus.candidates])
    before, areas = rows.copy(), area_vectors(MODEL.model_key).matrix
    result = area_similarities(rows, areas, unit_mean(rows))
    assert np.array_equal(result, area_similarities(rows, areas, unit_mean(rows)))
    reverse = area_similarities(rows[::-1], areas, unit_mean(rows[::-1]))
    assert np.allclose(result, reverse[::-1], atol=1e-12)
    assert np.array_equal(rows, before)


# --- quality on the corpus -----------------------------------------------------------


def test_every_area_places_at_least_seventy_percent_of_its_stories(corpus, vectors):
    placed = placements(corpus, vectors)
    for area in AREAS:
        mine = [item for item in placed if item.story.areas[0] == area]
        wrong = [(item.story.title, item.nearest) for item in mine if not item.right]
        assert len(wrong) <= 0.3 * len(mine), f"{area}: {wrong}"


def test_readme_figures_match_the_measurement(corpus, vectors):
    placed = placements(corpus, vectors)
    for expected in (
        readme_table(placed),
        margin_line(placed, right=True),
        margin_line(placed, right=False),
    ):
        assert expected in README, f"update the README with:\n{expected}"


def test_chosen_areas_alone_order_the_corpus_for_a_reader_without_other_signals(corpus, vectors):
    persona = corpus.persona("quiet-chooser")
    order = area_order(corpus, vectors, persona.areas)
    assert not persona.signals
    assert precision(corpus, persona, order) == 1.0
