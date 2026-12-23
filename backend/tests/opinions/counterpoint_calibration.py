"""Calibrate counterpoints on the synthetic Opinion corpus, offline (#96).

Links the Perspectives of every corpus Story with `opinions.domain.counterpoints`
over a sweep of minimum similarities, and scores the links against the corpus
`counterpoint_group` labels. It does so for two sets of groups: those labelled
by hand, which hold most of the evidence, and those the engine forms at the
defaults. Next to the mutual rule it scores the one-sided rule ADR-0018 first
described, where each Perspective takes its best target. Needs no database, no
model and no network.

    uv run --locked python -m tests.opinions.counterpoint_calibration

The figures in docs/architecture/opinion-engine.md ("Counterpoints") come from
this command. All figures are synthetic.
"""

from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from itertools import combinations

import numpy as np

from opinions.domain.counterpoints import (
    Candidate,
    best_target,
    centroid_similarities,
    link_counterpoints,
)
from opinions.domain.grouping import TopicCorrection, group_opinions
from opinions.domain.lifecycle import PositionValue
from tests.opinions import grouping_calibration as grouping
from tests.opinions.opinion_metrics import (
    CounterpointReport,
    evaluate_counterpoints,
    majority_group,
)

LABELLED, ENGINE = "labelled groups", "engine groups"
MUTUAL, ONE_SIDED = "mutual", "one-sided"
CHOSEN_CORRECTION = TopicCorrection.NONE
CHOSEN_DISTANCE = 0.24
# Where the printed sweep stops: below, most links are wrong.
FLOOR = {LABELLED: 0.79, ENGINE: 0.70}


@dataclass(frozen=True)
class StoryGroups:
    story_id: str
    members: tuple[tuple[int, ...], ...]  # Opinion IDs per candidate
    candidates: tuple[Candidate, ...]


def _labelled(story, correction: TopicCorrection) -> StoryGroups:
    data = grouping.corpus_input()
    vectors = grouping._corrected_story_vectors(correction, story.id)
    groups = defaultdict(list)
    for opinion in story.opinions:
        if not opinion.is_singleton:
            groups[opinion.position, opinion.group].append(opinion.id)
    members, candidates = [], []
    for (position, _), ids in groups.items():
        centre = np.mean([vectors[opinion_id] for opinion_id in ids], axis=0)
        centre /= np.linalg.norm(centre)
        members.append(tuple(sorted(data.opinion_ids[opinion_id] for opinion_id in ids)))
        candidates.append(Candidate(position, tuple(centre.tolist()), None))
    return StoryGroups(story.id, tuple(members), tuple(candidates))


def _engine(story) -> StoryGroups:
    data = grouping.corpus_input()
    parameters = grouping.parameters(CHOSEN_CORRECTION, CHOSEN_DISTANCE)
    formed = group_opinions(data.story_input(story.id), [], parameters).groups
    return StoryGroups(
        story.id,
        tuple(tuple(sorted(group.member_ids)) for group in formed),
        tuple(Candidate(group.position, group.centroid, None) for group in formed),
    )


@cache
def corpus_groups(
    kind: str, correction: TopicCorrection = CHOSEN_CORRECTION
) -> tuple[StoryGroups, ...]:
    stories = grouping.corpus_input().corpus.stories
    if kind == ENGINE:
        return tuple(_engine(story) for story in stories)
    return tuple(_labelled(story, correction) for story in stories)


def _links(groups: StoryGroups, rule: str, minimum: float) -> list[tuple[int, int]]:
    if rule == MUTUAL:
        return [(x.source, x.target) for x in link_counterpoints(groups.candidates, minimum)]
    if not groups.candidates:
        return []
    similarity = centroid_similarities(groups.candidates)
    targets = (
        best_target(index, groups.candidates, similarity, minimum)
        for index in range(len(groups.candidates))
    )
    return [(source, target) for source, target in enumerate(targets) if target is not None]


def score(stories: tuple[StoryGroups, ...], rule: str, minimum: float) -> CounterpointReport:
    assignment, relations = {}, []
    for groups in stories:
        for index, members in enumerate(groups.members):
            assignment |= {opinion: (groups.story_id, index) for opinion in members}
        relations += [
            ((groups.story_id, source), (groups.story_id, target))
            for source, target in _links(groups, rule, minimum)
        ]
    return evaluate_counterpoints(grouping.corpus_input().labels(), assignment, relations)


@dataclass(frozen=True)
class Pair:
    similarity: float
    same_point: bool
    groups: tuple[str | None, str | None]


def pairs(stories: tuple[StoryGroups, ...]) -> list[Pair]:
    """Every pair of groups that may be linked, most similar first."""

    labels = grouping.corpus_input().labels()
    found = []
    for groups in stories:
        similarity = centroid_similarities(groups.candidates)
        for left, right in combinations(range(len(groups.candidates)), 2):
            positions = {groups.candidates[left].position, groups.candidates[right].position}
            if len(positions) == 1 or PositionValue.UNDECIDED in positions:
                continue
            points = {labels[groups.members[end][0]].counterpoint_group for end in (left, right)}
            names = tuple(majority_group(labels, groups.members[end]) for end in (left, right))
            found.append(
                Pair(float(similarity[left, right]), len(points) == 1 and None not in points, names)
            )
    return sorted(found, key=lambda pair: -pair.similarity)


def possible_sources(stories: tuple[StoryGroups, ...]) -> int:
    """Groups with at least one true counterpoint: the most links that can be right."""

    return len({name for pair in pairs(stories) if pair.same_point for name in pair.groups})


def main() -> None:
    runs = [
        (LABELLED, corpus_groups(LABELLED)),
        (  # not comparable: this correction lowers every similarity
            f"{LABELLED}, story-direction",
            corpus_groups(LABELLED, TopicCorrection.STORY_DIRECTION),
        ),
        (ENGINE, corpus_groups(ENGINE)),
    ]
    for name, stories in runs:
        ranked, possible = pairs(stories), possible_sources(stories)
        same = sum(pair.same_point for pair in ranked)
        print(f"\n== {name}: {len(ranked)} pairs, {same} on the same point, {possible} sources")
        for pair in ranked[:8]:
            verdict = "same point" if pair.same_point else "different"
            print(f"   {pair.similarity:.4f}  {verdict:10}  {' / '.join(map(str, pair.groups))}")
        for rule in (ONE_SIDED, MUTUAL):
            previous = None
            for pair in ranked:
                report = score(stories, rule, pair.similarity)
                figures = (report.relation_count, report.correct_count)
                if figures == previous or not report.relation_count:
                    continue
                previous = figures
                if pair.similarity < FLOOR.get(name, 0.1):
                    break
                print(
                    f"{rule:9} >= {pair.similarity:.4f}  links={report.relation_count} "
                    f"correct={report.correct_count} P={report.precision:.3f} "
                    f"R={report.correct_count / possible:.3f}"
                )


if __name__ == "__main__":
    main()
