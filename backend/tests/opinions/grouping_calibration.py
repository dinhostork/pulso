"""Calibrate Perspective grouping on the synthetic Opinion corpus, offline (#92).

Runs `opinions.domain.grouping.group_opinions` over the recorded local-model
vectors of every corpus Story, for each topic correction and a grid of
`max_distance` values, and scores the result with `opinion_metrics`. Needs no
database, no model and no network.

    uv run --locked python -m tests.opinions.grouping_calibration

prints, per correction, every grid value where a figure changes, the largest
value with no false merge that passes the small-group gate, and the margins
between the farthest same-group pair and the nearest hard negative. The
figures in docs/architecture/opinion-engine.md ("Quality history") come from
this command. All figures are synthetic.
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from itertools import combinations

import numpy as np

from opinions.domain.grouping import (
    GroupingParameters,
    OpinionVector,
    TopicCorrection,
    group_opinions,
)
from tests.opinions.opinion_corpus import Corpus, read_corpus
from tests.opinions.opinion_metrics import GroupingReport, OpinionLabel, evaluate_grouping
from tests.opinions.recorded_embeddings import RECORDING_PATH
from tests.semantic.recorded import decode, text_key

MIN_MEMBERS = 3
PARTITION_BOUND = 1000
LINEAGE_MIN_JACCARD = 0.5
GRID_STEP = 0.0025
GRIDS = {
    TopicCorrection.NONE: (0.05, 0.60),
    TopicCorrection.STORY_DIRECTION: (0.30, 1.00),
    TopicCorrection.PARTITION_CENTRE: (0.50, 1.20),
}


@dataclass(frozen=True)
class CorpusInput:
    """The corpus as grouping input: integer Opinion IDs in corpus-ID order."""

    corpus: Corpus
    opinion_ids: dict[str, int]
    vectors: dict[str, tuple[float, ...]]

    def story_input(self, story_id: str) -> list[OpinionVector]:
        story = next(story for story in self.corpus.stories if story.id == story_id)
        return [
            OpinionVector(self.opinion_ids[opinion.id], opinion.position, self.vectors[opinion.id])
            for opinion in story.opinions
        ]

    def labels(self) -> dict[int, OpinionLabel]:
        return {
            self.opinion_ids[opinion.id]: OpinionLabel(
                partition=(opinion.story, opinion.position.value),
                group=None if opinion.is_singleton else opinion.group,
                counterpoint_group=opinion.counterpoint_group,
            )
            for opinion in self.corpus.opinions
        }


@cache
def corpus_input() -> CorpusInput:
    corpus = read_corpus()
    recorded = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))["vectors"]
    ordered = sorted(corpus.opinions, key=lambda opinion: opinion.id)
    return CorpusInput(
        corpus=corpus,
        opinion_ids={opinion.id: number for number, opinion in enumerate(ordered, start=1)},
        vectors={
            opinion.id: tuple(decode(recorded[text_key(opinion.body)])) for opinion in ordered
        },
    )


def parameters(correction: TopicCorrection, max_distance: float) -> GroupingParameters:
    return GroupingParameters(
        correction=correction,
        max_distance=max_distance,
        min_members=MIN_MEMBERS,
        partition_bound=PARTITION_BOUND,
        lineage_min_jaccard=LINEAGE_MIN_JACCARD,
    )


def assignment(grouping: GroupingParameters) -> dict[int, tuple[str, int]]:
    """Opinion ID -> (Story, group index) over every corpus Story."""

    data = corpus_input()
    assigned = {}
    for story in data.corpus.stories:
        result = group_opinions(data.story_input(story.id), [], grouping)
        for index, group in enumerate(result.groups):
            for member in group.members:
                assigned[member.opinion_id] = (story.id, index)
    return assigned


def score(grouping: GroupingParameters) -> GroupingReport:
    return evaluate_grouping(corpus_input().labels(), assignment(grouping), min_members=MIN_MEMBERS)


def _corrected_story_vectors(correction: TopicCorrection, story_id: str) -> dict[str, np.ndarray]:
    """Corpus Opinion ID -> its vector after `correction`, as the grouping sees it."""

    from opinions.domain.grouping import _corrected, _unit_rows  # calibration only

    data = corpus_input()
    story = next(story for story in data.corpus.stories if story.id == story_id)
    unit = _unit_rows(np.array([data.vectors[o.id] for o in story.opinions], dtype=np.float64))
    rows = defaultdict(list)
    for row, opinion in enumerate(story.opinions):
        rows[opinion.position].append(row)
    partitions = [np.array(indexes, dtype=np.intp) for indexes in rows.values()]
    corrected = _corrected(unit, partitions, correction)
    return {opinion.id: corrected[row] for row, opinion in enumerate(story.opinions)}


@dataclass(frozen=True)
class Margins:
    farthest_same_group: float
    nearest_hard_negative: float
    nearest_other_group: float

    @property
    def hard_negative_margin(self) -> float:
        return self.nearest_hard_negative - self.farthest_same_group


def margins(correction: TopicCorrection) -> Margins:
    """Cosine distances after correction, within partitions.

    Hard negatives are the pairs of `hard_negative` Opinions that share a
    partition (the corpus pairs them that way).
    """

    data = corpus_input()
    farthest, nearest_negative, nearest_other = 0.0, 2.0, 2.0
    for story in data.corpus.stories:
        vectors = _corrected_story_vectors(correction, story.id)
        for left, right in combinations(story.opinions, 2):
            if left.position != right.position:
                continue
            distance = float(1.0 - vectors[left.id] @ vectors[right.id])
            grouped = not left.is_singleton and not right.is_singleton
            if grouped and left.group == right.group:
                farthest = max(farthest, distance)
            elif grouped:
                nearest_other = min(nearest_other, distance)
                if "hard_negative" in left.cases and "hard_negative" in right.cases:
                    nearest_negative = min(nearest_negative, distance)
    return Margins(farthest, nearest_negative, nearest_other)


def grid(correction: TopicCorrection) -> list[float]:
    low, high = GRIDS[correction]
    steps = round((high - low) / GRID_STEP)
    return [round(low + step * GRID_STEP, 4) for step in range(steps + 1)]


def passes_gate(report: GroupingReport) -> bool:
    return report.small_group_recovery == 1.0


def best_split_preferring(correction: TopicCorrection) -> tuple[float, GroupingReport] | None:
    """The largest grid value with precision 1.0 (no false merge) that passes the gate."""

    found = None
    for value in grid(correction):
        report = score(parameters(correction, value))
        if report.precision == 1.0 and passes_gate(report):
            found = (value, report)
    return found


def _row(value: float, report: GroupingReport) -> str:
    return (
        f"{value:.4f}  P={report.precision:.3f} R={report.recall:.3f} "
        f"singleton={report.singleton_retention:.3f} small={report.small_group_recovery:.3f} "
        f"minority={report.minority_retention:.3f} pairs={report.predicted_pair_count}"
    )


def main() -> None:
    data = corpus_input()
    print(f"corpus: {len(data.corpus.stories)} Stories, {len(data.opinion_ids)} Opinions")
    for correction in TopicCorrection:
        print(f"\n== {correction.value}")
        previous = None
        for value in grid(correction):
            report = score(parameters(correction, value))
            figures = (
                round(report.precision, 3),
                round(report.recall, 3),
                report.small_group_recovery,
                round(report.minority_retention, 3),
                report.singleton_retention,
            )
            if figures != previous:
                print(_row(value, report))
                previous = figures
        found = best_split_preferring(correction)
        print("best:", _row(*found) if found else "no value passes precision 1.0 and the gate")
        print(margins(correction))


if __name__ == "__main__":
    main()
