"""Run the ranking rule (#135) or the model (#139) on the corpus personas.

Two orders are measured. The *affinity order* is what the rule believes about
interest, before the mix, and is what the single mean vector is compared with.
The *page* is what a reader gets: the mix leaves 6 affinity places in the first
10, so its precision there cannot approach 1. Exploration depends on the seed,
so page figures are the mean of `SEEDS` refreshes.
"""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from statistics import fmean

import numpy as np

from recommendation.application.area_vectors import area_vectors
from recommendation.domain.affinity import affinities
from recommendation.domain.areas import InterestArea
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.ranking import (
    RULE_WEIGHTS,
    KindWeights,
    Ranking,
    RankingParameters,
    Reason,
    affinity_order,
    affinity_scores,
    rank,
)
from recommendation.domain.signals import (
    STRONG_WEIGHT,
    Candidate,
    ReaderSignals,
    StorySignal,
)
from recommendation.evaluation.personas import reader_signals
from recommendation.evaluation.ranking_corpus import AREAS, Persona, RankingCorpus
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.recommendation.ranking_baselines import baseline_precision, precision

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
SEEDS = range(30)
AREA_MATRIX = area_vectors(LocalEmbeddingProvider.identity.model_key).matrix
RULE = RankingParameters()
#: Every similarity counts, so that two orders are compared and not two cuts (#160).
NO_MINIMUM = replace(RULE, min_area_similarity=-1, min_story_similarity=-1)
#: The same rule on plain similarities, to confirm that centring helps.
RAW = replace(NO_MINIMUM, affinity=replace(RULE.affinity, min_centred_candidates=10_000))
#: The first page, and three of them: weak matches used to pile up after the first.
REASON_LIMITS = (20, 60)


class CorpusRanker:
    def __init__(self, corpus: RankingCorpus, vectors, weights: KindWeights = RULE_WEIGHTS):
        self.corpus, self.vectors, self.weights = corpus, vectors, weights
        # A higher ID wins a tie in Latest, and the baseline breaks ties by name.
        self.ids = {name: n for n, name in enumerate(sorted(corpus.stories, reverse=True), 1)}
        self.names = {number: name for name, number in self.ids.items()}
        sources = sorted({story.source for story in corpus.stories.values()})
        self.candidates = tuple(
            Candidate(
                story_id=self.ids[story.id],
                created_at=NOW - timedelta(hours=story.published_hours_ago),
                published_at=NOW - timedelta(hours=story.published_hours_ago),
                source_ids=(sources.index(story.source),),
                vector=vectors[story.id],
            )
            for story in corpus.candidates
        )

    def reader(self, persona: Persona) -> ReaderSignals:
        return reader_signals(persona, self.vectors, story_ids=self.ids, now=NOW)

    def rank(self, persona: Persona, *, seed=0, parameters=RULE, **changes) -> Ranking:
        arguments = {"areas": AREA_MATRIX, "now": NOW, "seed": seed, "parameters": parameters}
        arguments["weights"] = self.weights
        return rank(self.candidates, self.reader(persona), **(arguments | changes))

    def page(self, persona: Persona, **arguments) -> list[str]:
        return [self.names[card.story_id] for card in self.rank(persona, **arguments).cards]

    def by_affinity(self, persona: Persona, parameters=RULE) -> list[str]:
        """The candidates by the rule's score alone."""

        pool = sorted(
            self.candidates, key=lambda item: (item.created_at, item.story_id), reverse=True
        )
        found = affinities(
            pool, self.reader(persona), AREA_MATRIX, now=NOW, parameters=parameters.affinity
        )
        order = affinity_order(
            affinity_scores(found, parameters, self.weights), np.zeros(len(pool), dtype=bool)
        )
        names = [self.names[pool[index].story_id] for index in order]
        return [name for name in names if name not in persona.dismissed]

    def right_reasons(self, reader: ReaderSignals, areas: set[str], limit: int) -> tuple[int, int]:
        """Of the cards explained by a signal, how many are about one of `areas`; and how many."""

        ranking = rank(
            self.candidates,
            reader,
            areas=AREA_MATRIX,
            now=NOW,
            seed=0,
            limit=limit,
            weights=self.weights,
        )
        explained = [
            card for card in ranking.cards if card.reason not in (Reason.RECENT, Reason.EXPLORATION)
        ]
        stories = [self.corpus.stories[self.names[card.story_id]] for card in explained]
        return sum(bool(areas & set(story.areas)) for story in stories), len(stories)

    def area_reasons(self, area: str, limit: int) -> tuple[int, int]:
        """`right_reasons` for a reader who only chose `area`."""

        return self.right_reasons(ReaderSignals(areas=(InterestArea(area),)), {area}, limit)

    def saved_reasons(self, limit: int) -> tuple[int, int]:
        """`right_reasons` summed over readers who only saved one Story of the history."""

        results = []
        for story in self.corpus.stories.values():
            if story.set == "HISTORY":
                saved = StorySignal(
                    kind=ProfileEntryKind.SAVED,
                    story_id=self.ids[story.id],
                    weight=STRONG_WEIGHT,
                    evidence_at=NOW - timedelta(days=3),
                    vector=self.vectors[story.id],
                )
                reader = ReaderSignals(stories=(saved,))
                results.append(self.right_reasons(reader, set(story.areas), limit))
        return sum(right for right, _ in results), sum(shown for _, shown in results)

    def figures(self, persona: Persona) -> dict[str, float]:
        """Precision at 10 of every order, without the Stories already signalled."""

        def score(ranking: Sequence[str]) -> float:
            return precision(self.corpus, persona, ranking)

        return baseline_precision(self.corpus, persona, self.vectors) | {
            "affinity": score(self.by_affinity(persona)),
            "affinity_raw": score(self.by_affinity(persona, RAW)),
            "page": fmean(score(self.page(persona, seed=seed)) for seed in SEEDS),
        }


COLUMNS = ("latest", "random", "single_mean", "affinity_raw", "affinity", "page")


def readme_row(name: str, split: str, figures: dict[str, float]) -> str:
    return f"| {name} | {split} | {' | '.join(f'{figures[key]:.2f}' for key in COLUMNS)} |"


def mean_figures(figures: Sequence[dict[str, float]]) -> dict[str, float]:
    return {key: fmean(item[key] for item in figures) for key in COLUMNS}


def reasons_table(ranker: CorpusRanker) -> str:
    """Right reasons of all explained cards, for each area and for one saved Story."""

    def row(name: str, results: Sequence[tuple[int, int]]) -> str:
        return f"| {name} | {' | '.join(f'{right} of {shown}' for right, shown in results)} |"

    by_area = {
        area: [ranker.area_reasons(area, limit) for limit in REASON_LIMITS] for area in AREAS
    }
    totals = [tuple(map(sum, zip(*column, strict=True))) for column in zip(*by_area.values())]
    return "\n".join(
        [
            *(row(f"`{area}`", results) for area, results in by_area.items()),
            row("**All areas**", totals),
            row("One saved Story", [ranker.saved_reasons(limit) for limit in REASON_LIMITS]),
        ]
    )


def readme_table(ranker: CorpusRanker) -> str:
    """One row for each persona with interests, and the mean of each split."""

    lines = []
    for split, label in (("CALIBRATION", "calibration"), ("HELD_OUT", "held-out")):
        personas = [persona for persona in ranker.corpus.split(split) if persona.interests]
        figures = [ranker.figures(persona) for persona in personas]
        lines += [
            readme_row(f"`{persona.id}`", label, item)
            for persona, item in zip(personas, figures, strict=True)
        ]
        lines.append(readme_row("**Mean**", label, mean_figures(figures)))
    return "\n".join(lines)
