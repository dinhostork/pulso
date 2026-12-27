"""The rule (#135) and the model (#139) on the corpus personas, calibration and held-out apart.

Held-out personas choose no weight. One rule did follow a look at them: the
minimum of two cards for each interest. The corpus README says so.
"""

from statistics import fmean

import pytest

from recommendation.application.ranking_model import ranking_model
from recommendation.domain.ranking import RULE_WEIGHTS
from recommendation.evaluation.personas import corpus_vectors
from recommendation.evaluation.ranking_corpus import AREAS, CORPUS_PATH, read_corpus
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.recommendation import ranking_metrics as metrics
from tests.recommendation.ranking_baselines import describe, precision
from tests.recommendation.rule_evaluation import (
    NO_MINIMUM,
    RAW,
    REASON_LIMITS,
    CorpusRanker,
    mean_figures,
    readme_table,
    reasons_table,
)

README = (CORPUS_PATH.parent / "README.md").read_text(encoding="utf-8")
SEEDS = range(100)
SPLITS = ("CALIBRATION", "HELD_OUT")


@pytest.fixture(scope="module")
def corpus():
    return read_corpus()


@pytest.fixture(scope="module", params=["rule", "model"])
def ranker(corpus, request):
    model = ranking_model(LocalEmbeddingProvider.identity.model_key)
    weights = RULE_WEIGHTS if request.param == "rule" else model.weights
    return CorpusRanker(corpus, corpus_vectors(corpus), weights)


@pytest.fixture(scope="module")
def figures(corpus, ranker):
    return {persona.id: ranker.figures(persona) for persona in corpus.personas if persona.interests}


@pytest.fixture(scope="module")
def pages(corpus, ranker):
    return {
        persona.id: [ranker.page(persona, seed=seed) for seed in SEEDS]
        for persona in corpus.personas
    }


def averages(corpus, figures, split):
    return mean_figures([figures[p.id] for p in corpus.split(split) if p.interests])


@pytest.mark.parametrize("split", SPLITS)
def test_the_affinity_order_beats_every_baseline_on_average(corpus, figures, split):
    mean = averages(corpus, figures, split)
    assert mean["affinity"] > max(mean["latest"], mean["random"], mean["single_mean"]), mean


@pytest.mark.parametrize("split", SPLITS)
def test_centring_beats_plain_similarities(corpus, ranker, split):
    """Without the minimum of #160, which only centred similarities can miss."""

    def mean(parameters):
        return fmean(
            precision(corpus, persona, ranker.by_affinity(persona, parameters))
            for persona in corpus.split(split)
            if persona.interests
        )

    assert mean(NO_MINIMUM) > mean(RAW)


def share(result):
    right, shown = result
    return right / shown


@pytest.mark.parametrize("limit", REASON_LIMITS)
def test_a_chosen_area_explains_stories_about_it(ranker, limit):
    """#160: every area on its own, on the first page and three pages down."""

    results = {area: ranker.area_reasons(area, limit) for area in AREAS}
    assert min(share(result) for result in results.values()) >= 0.9, results
    # The cut must not empty the page: 11 candidates or more are about each area.
    assert min(right for right, _ in results.values()) >= 8, results


def test_a_saved_story_explains_mostly_stories_that_share_an_area(ranker):
    assert share(ranker.saved_reasons(60)) >= 0.75


@pytest.mark.parametrize("split", SPLITS)
def test_the_finished_page_beats_latest_and_random_on_average(corpus, figures, split):
    mean = averages(corpus, figures, split)
    assert mean["page"] > max(mean["latest"], mean["random"]), mean


def test_no_persona_is_worse_than_latest(corpus, ranker, figures):
    for persona in corpus.personas:
        if persona.interests:
            found = figures[persona.id]
            report = describe(corpus, persona, ranker.page(persona))
            assert min(found["page"], found["affinity"]) >= found["latest"], report


def test_a_reader_with_several_interests_sees_all_of_them_in_every_refresh(corpus, pages):
    several = [persona for persona in corpus.personas if len(persona.interests) > 1]
    assert {len(persona.interests) for persona in several} >= {2, 3}
    for persona in several:
        for page in pages[persona.id]:
            covered = metrics.interest_coverage(page, corpus.story_areas, persona.interests)
            assert covered == 1.0, describe(corpus, persona, page)


def test_no_area_takes_more_than_sixty_percent_of_the_first_page(corpus, pages):
    for persona in corpus.personas:
        for page in pages[persona.id]:
            share = metrics.area_concentration(page, corpus.story_areas)
            assert share <= 0.6, describe(corpus, persona, page)


def test_the_newcomer_gets_exactly_latest(corpus, ranker):
    newcomer = corpus.persona("newcomer")
    newest_first = [
        s.id for s in sorted(corpus.candidates, key=lambda s: (s.published_hours_ago, s.id))
    ]
    assert ranker.page(newcomer) == newest_first
    assert not ranker.rank(newcomer).personalized


def test_a_saved_candidate_is_not_lifted_by_itself(corpus, ranker):
    persona = corpus.persona("gadget-reader")
    (saved,) = [
        signal.story
        for signal in persona.signals
        if signal.story in {story.id for story in corpus.candidates}
    ]
    assert ranker.by_affinity(persona)[0] != saved


def test_dismissed_and_repeated_stories_leave_the_first_page(corpus, pages):
    for persona in corpus.personas:
        for page in pages[persona.id]:
            assert not set(page) & set(persona.dismissed)
            if persona.signals or persona.areas:
                rate = metrics.repeated_exposure_rate(
                    page, persona.exposures, persona.signal_stories
                )
                assert rate == 0.0, describe(corpus, persona, page)


def test_the_readme_figures_match(ranker):
    assert readme_table(ranker) in README
    assert reasons_table(ranker) in README
