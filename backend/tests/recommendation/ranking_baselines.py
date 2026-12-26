"""Simple orders a real ranker must beat on the corpus (#129).

- Latest: newest first, the order of `/api/feed`.
- Random: the mean score of `RANDOM_ORDERS` seeded shuffles.
- Single mean vector: raw cosine similarity to the mean of the persona's Story
  signals. Chosen areas are not used, so a persona without Story signals gets
  Latest; `area_evaluation` orders by chosen areas.

Stories the persona already gave a signal on are left out before scoring:
finding a saved Story again says nothing about a ranker.
"""

import random
from collections.abc import Callable, Mapping, Sequence
from statistics import fmean

import numpy as np

from recommendation.evaluation.ranking_corpus import Persona, RankingCorpus
from tests.recommendation.ranking_metrics import precision_at

RANDOM_ORDERS = 200
Vectors = Mapping[str, Sequence[float]]


def latest(corpus: RankingCorpus) -> list[str]:
    return [
        story.id for story in sorted(corpus.candidates, key=lambda s: (s.published_hours_ago, s.id))
    ]


def shuffled(corpus: RankingCorpus, seed: int) -> list[str]:
    order = sorted(story.id for story in corpus.candidates)
    random.Random(seed).shuffle(order)
    return order


def _unit(vectors: np.ndarray) -> np.ndarray:
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


def single_mean(corpus: RankingCorpus, persona: Persona, vectors: Vectors) -> list[str]:
    if not persona.signals:
        return latest(corpus)
    signals = _unit(np.array([vectors[story] for story in sorted(persona.signal_stories)]))
    center = _unit(signals.mean(axis=0))
    order = latest(corpus)
    scores = _unit(np.array([vectors[story] for story in order])) @ center
    # Ties keep Latest order.
    return [order[i] for i in np.argsort(-scores, kind="stable")]


def scored_order(persona: Persona, ranking: Sequence[str]) -> list[str]:
    return [story for story in ranking if story not in persona.signal_stories]


def precision(corpus: RankingCorpus, persona: Persona, ranking: Sequence[str]) -> float:
    return precision_at(scored_order(persona, ranking), corpus.story_areas, persona.interests)


def baseline_precision(corpus: RankingCorpus, persona: Persona, vectors: Vectors) -> dict:
    """Precision at 10 of the three baselines for one persona."""

    def score(order: Callable[[int], list[str]], runs: int = 1) -> float:
        return fmean(precision(corpus, persona, order(seed)) for seed in range(runs))

    return {
        "latest": score(lambda _: latest(corpus)),
        "random": score(lambda seed: shuffled(corpus, seed), RANDOM_ORDERS),
        "single_mean": score(lambda _: single_mean(corpus, persona, vectors)),
    }


def describe(corpus: RankingCorpus, persona: Persona, ranking: Sequence[str]) -> str:
    """What a failing quality test prints: the persona and its first ten titles."""

    lines = [f"{persona.id} ({persona.kind}, {persona.split}) wants {', '.join(persona.interests)}"]
    for place, story in enumerate(scored_order(persona, ranking)[:10], start=1):
        record = corpus.stories[story]
        lines.append(f"{place:>2}. [{'/'.join(record.areas)}] {record.title}")
    return "\n".join(lines)
