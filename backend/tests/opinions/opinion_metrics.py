"""Score an Opinion -> Perspective grouping against corpus labels (#91).

This module measures; it never groups. It takes ground truth
(`{opinion_id: OpinionLabel}`) and an assignment produced elsewhere
(`{opinion_id: group_id or None}`), and for counterpoints a set of relations
between predicted groups. Group ids are opaque; `None` or a missing Opinion
means unassigned. Definitions, all over unordered pairs of distinct Opinions:

- E, expected pairs: two Opinions of the same partition with the same
  non-singleton `group`.
- P, predicted pairs: two Opinions of the same partition, both assigned to one
  group. Pairs that join two partitions are never valid (Perspectives are
  formed within one partition) and are counted as `cross_partition_pairs`.
- precision = |E ∩ P| / |P|;  recall = |E ∩ P| / |E|.
- singleton retention: the share of singleton-labelled Opinions left
  unassigned.
- small-group recovery: the share of small groups (exactly 3 Opinions in a
  partition of 3 to 5) whose predicted group is exactly the labelled group.
- minority retention: the share of labelled groups of 3 or 4 Opinions that are
  recovered. A group is recovered when one predicted group holds at least
  `min_members` of its Opinions and those Opinions are a strict majority of
  that predicted group.
- counterpoint precision: the share of predicted relations whose two ends
  map, each by strict majority, to labelled groups with the same
  `counterpoint_group` under different positions. An end without a majority
  label makes the relation wrong.

Zero denominators are defined, never NaN: with nothing predicted, precision is
1.0; with nothing expected, recall and the retention figures are 1.0.
"""

from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass
from itertools import combinations

MIN_MEMBERS = 3
MINORITY_SIZES = (3, 4)
SMALL_GROUP_SIZE = 3
SMALL_PARTITION = range(3, 6)


@dataclass(frozen=True)
class OpinionLabel:
    """Ground truth for one Opinion: its partition, argument group and counterpoint."""

    partition: tuple[Hashable, str]  # (story, position)
    group: str | None  # None: must stay unassigned
    counterpoint_group: str | None = None

    @property
    def position(self) -> str:
        return self.partition[1]


@dataclass(frozen=True)
class GroupingReport:
    precision: float
    recall: float
    expected_pair_count: int
    predicted_pair_count: int
    true_pair_count: int
    cross_partition_pairs: int
    singleton_retention: float
    singletons_assigned: tuple[Hashable, ...]
    small_group_recovery: float
    small_groups_missed: tuple[str, ...]
    minority_retention: float
    minority_groups_missed: tuple[str, ...]

    def describe(self) -> str:
        lines = [
            f"precision={self.precision:.4f} recall={self.recall:.4f} "
            f"pairs expected={self.expected_pair_count} predicted={self.predicted_pair_count} "
            f"true={self.true_pair_count} cross_partition={self.cross_partition_pairs}",
            f"singleton_retention={self.singleton_retention:.4f} "
            f"small_group_recovery={self.small_group_recovery:.4f} "
            f"minority_retention={self.minority_retention:.4f}",
        ]
        if self.singletons_assigned:
            lines.append(f"SINGLETONS ASSIGNED {list(self.singletons_assigned)}")
        if self.small_groups_missed:
            lines.append(f"SMALL GROUPS MISSED {list(self.small_groups_missed)}")
        if self.minority_groups_missed:
            lines.append(f"MINORITY GROUPS MISSED {list(self.minority_groups_missed)}")
        return "\n".join(lines)


@dataclass(frozen=True)
class CounterpointReport:
    precision: float
    relation_count: int
    correct_count: int
    wrong_relations: tuple[tuple[Hashable, Hashable], ...]


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 1.0


def _assigned(assignment: Mapping[Hashable, Hashable | None], opinion: Hashable):
    return assignment.get(opinion)


def _members(assignment, opinions: Iterable[Hashable]) -> dict[Hashable, set]:
    grouped = defaultdict(set)
    for opinion in opinions:
        group = _assigned(assignment, opinion)
        if group is not None:
            grouped[group].add(opinion)
    return grouped


def labelled_groups(labels: Mapping[Hashable, OpinionLabel]) -> dict[str, set]:
    grouped = defaultdict(set)
    for opinion, label in labels.items():
        if label.group is not None:
            grouped[label.group].add(opinion)
    return dict(grouped)


def small_groups(labels: Mapping[Hashable, OpinionLabel]) -> tuple[str, ...]:
    partitions = Counter(label.partition for label in labels.values())
    found = []
    for group, members in labelled_groups(labels).items():
        partition = labels[next(iter(members))].partition
        if len(members) == SMALL_GROUP_SIZE and partitions[partition] in SMALL_PARTITION:
            found.append(group)
    return tuple(sorted(found))


def _recovered(members: set, predicted: Mapping[Hashable, set], min_members: int) -> bool:
    for cluster in predicted.values():
        overlap = len(members & cluster)
        if overlap >= min_members and overlap * 2 > len(cluster):
            return True
    return False


def evaluate_grouping(
    labels: Mapping[Hashable, OpinionLabel],
    assignment: Mapping[Hashable, Hashable | None],
    *,
    min_members: int = MIN_MEMBERS,
) -> GroupingReport:
    opinions = sorted(labels, key=repr)
    expected, predicted, cross = set(), set(), 0
    for left, right in combinations(opinions, 2):
        pair = frozenset((left, right))
        same_partition = labels[left].partition == labels[right].partition
        group = labels[left].group
        if same_partition and group is not None and group == labels[right].group:
            expected.add(pair)
        joined = _assigned(assignment, left)
        if joined is not None and joined == _assigned(assignment, right):
            if same_partition:
                predicted.add(pair)
            else:
                cross += 1
    true = expected & predicted

    singletons = [o for o in opinions if labels[o].group is None]
    assigned = tuple(o for o in singletons if _assigned(assignment, o) is not None)

    clusters = _members(assignment, opinions)
    groups = labelled_groups(labels)
    small = small_groups(labels)
    small_missed = tuple(g for g in small if groups[g] not in clusters.values())
    minority = sorted(g for g, members in groups.items() if len(members) in MINORITY_SIZES)
    minority_missed = tuple(g for g in minority if not _recovered(groups[g], clusters, min_members))
    return GroupingReport(
        precision=_ratio(len(true), len(predicted)),
        recall=_ratio(len(true), len(expected)),
        expected_pair_count=len(expected),
        predicted_pair_count=len(predicted),
        true_pair_count=len(true),
        cross_partition_pairs=cross,
        singleton_retention=_ratio(len(singletons) - len(assigned), len(singletons)),
        singletons_assigned=assigned,
        small_group_recovery=_ratio(len(small) - len(small_missed), len(small)),
        small_groups_missed=small_missed,
        minority_retention=_ratio(len(minority) - len(minority_missed), len(minority)),
        minority_groups_missed=minority_missed,
    )


def majority_group(labels: Mapping[Hashable, OpinionLabel], members: Iterable[Hashable]):
    """The labelled group holding a strict majority of `members`, else None."""

    members = list(members)
    counts = Counter(labels[opinion].group for opinion in members)
    for group, count in counts.items():
        if group is not None and count * 2 > len(members):
            return group
    return None


def evaluate_counterpoints(
    labels: Mapping[Hashable, OpinionLabel],
    assignment: Mapping[Hashable, Hashable | None],
    relations: Iterable[tuple[Hashable, Hashable]],
) -> CounterpointReport:
    clusters = _members(assignment, labels)
    groups = labelled_groups(labels)
    relations = list(relations)
    wrong = []
    for source, target in relations:
        ends = [majority_group(labels, clusters.get(end, ())) for end in (source, target)]
        if None in ends:
            wrong.append((source, target))
            continue
        left, right = (labels[next(iter(groups[group]))] for group in ends)
        same_point = left.counterpoint_group is not None and (
            left.counterpoint_group == right.counterpoint_group
        )
        if not same_point or left.position == right.position:
            wrong.append((source, target))
    return CounterpointReport(
        precision=_ratio(len(relations) - len(wrong), len(relations)),
        relation_count=len(relations),
        correct_count=len(relations) - len(wrong),
        wrong_relations=tuple(wrong),
    )
