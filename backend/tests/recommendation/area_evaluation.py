"""Measure the interest areas on the ranking corpus (#133).

Every corpus Story, candidate or history, is compared with the eight areas,
centred on the mean of the candidates as in ranking. Its nearest area is right
when it is one of the labelled areas. The margin is the distance between the
two highest similarities.
"""

from dataclasses import dataclass

import numpy as np

from recommendation.application.area_vectors import area_vectors
from recommendation.domain.area_affinity import area_similarities, unit_mean
from recommendation.evaluation.ranking_corpus import AREAS, RankingCorpus, RankingStory
from semantic.local_embeddings import LocalEmbeddingProvider

MARGIN_QUANTILES = (0.1, 0.5, 0.9)


@dataclass(frozen=True)
class Placement:
    story: RankingStory
    nearest: str
    margin: float

    @property
    def right(self) -> bool:
        return self.nearest in self.story.areas


def corpus_similarities(corpus: RankingCorpus, vectors, stories) -> np.ndarray:
    mean = unit_mean(np.array([vectors[story.id] for story in corpus.candidates]))
    references = area_vectors(LocalEmbeddingProvider.identity.model_key).matrix
    return area_similarities(np.array([vectors[story.id] for story in stories]), references, mean)


def placements(corpus: RankingCorpus, vectors) -> list[Placement]:
    stories = list(corpus.stories.values())
    rows = corpus_similarities(corpus, vectors, stories)
    placed = []
    for story, row in zip(stories, rows, strict=True):
        second, first = np.sort(row)[-2:]
        placed.append(Placement(story, AREAS[int(row.argmax())], float(first - second)))
    return placed


def area_order(corpus: RankingCorpus, vectors, areas) -> list[str]:
    """Candidates by their highest similarity to one of the chosen areas."""

    stories = list(corpus.candidates)
    chosen = [AREAS.index(area) for area in areas]
    best = corpus_similarities(corpus, vectors, stories)[:, chosen].max(axis=1)
    return [stories[index].id for index in np.argsort(-best, kind="stable")]


def readme_table(placed: list[Placement]) -> str:
    """Accuracy by primary area, then how many Stories went to each area."""

    lines = []
    for area in AREAS:
        mine = [item for item in placed if item.story.areas[0] == area]
        accuracy = sum(item.right for item in mine) / len(mine)
        counts = [sum(item.nearest == other for item in mine) for other in AREAS]
        lines.append(f"| `{area}` | {accuracy:.2f} | {' | '.join(map(str, counts))} |")
    return "\n".join(lines)


def margin_line(placed: list[Placement], right: bool) -> str:
    margins = [item.margin for item in placed if item.right is right]
    figures = " | ".join(f"{value:.3f}" for value in np.quantile(margins, MARGIN_QUANTILES))
    return f"| {'Right' if right else 'Wrong'} | {len(margins)} | {figures} |"
