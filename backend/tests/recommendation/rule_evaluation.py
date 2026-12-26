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
    affinity_order,
    affinity_scores,
    rank,
)
from recommendation.domain.signals import (
    STRONG_WEIGHT,
    Candidate,
    Dismissal,
    ReaderSignals,
    StorySignal,
    reading_weight,
)
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.recommendation.ranking_baselines import baseline_precision, precision
from tests.recommendation.ranking_corpus import Persona, RankingCorpus

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
SEEDS = range(30)
AREA_MATRIX = area_vectors(LocalEmbeddingProvider.identity.model_key).matrix
RULE = RankingParameters()
#: The same rule on plain similarities, to confirm that centring helps.
RAW = replace(RULE, affinity=replace(RULE.affinity, min_centred_candidates=10_000))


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
        def weight(signal):
            if signal.kind != "READ":
                return STRONG_WEIGHT
            return reading_weight(
                long_read=signal.evidence == "READ_LONG",
                source_opened=signal.evidence == "SOURCE_OPENED",
            )

        return ReaderSignals(
            areas=tuple(InterestArea(area) for area in persona.areas),
            stories=tuple(
                StorySignal(
                    kind=ProfileEntryKind(signal.kind),
                    story_id=self.ids[signal.story],
                    weight=weight(signal),
                    evidence_at=NOW - timedelta(days=signal.days_ago),
                    vector=self.vectors[signal.story],
                )
                for signal in persona.signals
            ),
            dismissals=tuple(
                Dismissal(self.ids[story], self.vectors[story]) for story in persona.dismissed
            ),
            exposures={self.ids[story]: count for story, count in persona.exposures.items()},
        )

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
