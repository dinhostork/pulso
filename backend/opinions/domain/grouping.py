"""Deterministic Opinion -> Perspective grouping with stable lineage (#92).

A pure function over vectors: no Django, no database and no logging. The
caller (#94) reads one Story's eligible Opinions and their embeddings, passes
them here with the previous generation's Perspectives, and persists the
result. See docs/architecture/opinion-engine.md, "Grouping" and "Generations
and lineage".

Order and ties. Every input is sorted by Opinion ID before use, and every
choice has an explicit tie-break, so any input order gives identical output:

- the partition bound keeps the most recent Opinions by `(recency, opinion_id)`
  descending, the order of the `opinions_story_pos_time_idx` index;
- clustering is average linkage, found with the nearest-neighbour chain. A
  cluster is named by its smallest Opinion ID. Among equally near neighbours
  the chain prefers its previous element, then the smallest cluster ID;
- groups are returned per position in `PositionValue` order, then by smallest
  Opinion ID; members by Opinion ID;
- lineage pairs are taken by Jaccard descending, then previous lineage ID
  ascending, then the new group's smallest Opinion ID.

Arithmetic is float64 throughout. Similarities are never rounded here; the
caller rounds when it persists.
"""

import math
from collections.abc import Hashable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction

import numpy as np

from .lifecycle import PositionValue

ALGORITHM = "opinion-group-v1"
LINKAGE = "average"


class TopicCorrection(StrEnum):
    NONE = "none"
    STORY_DIRECTION = "story-direction"
    PARTITION_CENTRE = "partition-centre"


class GroupingError(ValueError):
    """Base class for invalid grouping input."""


class InvalidVectorError(GroupingError):
    """A vector is empty, zero or holds a non-finite value."""


class DimensionMismatchError(GroupingError):
    """Two vectors have different dimensions."""


class DuplicateOpinionError(GroupingError):
    """One Opinion ID appears twice in the input."""


class InvalidLineageError(GroupingError):
    """The previous generation repeats a lineage or an Opinion."""


class InvalidParametersError(GroupingError):
    """A grouping parameter is out of range."""


@dataclass(frozen=True)
class OpinionVector:
    """One eligible Opinion of the Story.

    `recency` orders Opinions for the partition bound (the caller passes
    `created_at`); larger is more recent.
    """

    opinion_id: int
    position: PositionValue
    vector: tuple[float, ...]
    recency: Hashable = 0


@dataclass(frozen=True)
class PreviousPerspective:
    lineage_id: int
    position: PositionValue
    member_ids: frozenset[int]


@dataclass(frozen=True)
class GroupingParameters:
    correction: TopicCorrection
    max_distance: float
    min_members: int
    partition_bound: int
    lineage_min_jaccard: float

    def __post_init__(self):
        if not isinstance(self.correction, TopicCorrection):
            raise InvalidParametersError("correction must be a TopicCorrection.")
        if not (math.isfinite(self.max_distance) and 0.0 <= self.max_distance <= 2.0):
            raise InvalidParametersError("max_distance must be within 0 and 2.")
        if self.min_members < 2:
            raise InvalidParametersError("min_members must be at least 2.")
        if self.partition_bound < 1:
            raise InvalidParametersError("partition_bound must be at least 1.")
        if not (0.0 < self.lineage_min_jaccard <= 1.0):
            raise InvalidParametersError("lineage_min_jaccard must be above 0 and at most 1.")

    @property
    def clustering_key(self) -> str:
        """Every parameter that changes which groups form (lineage does not)."""

        return (
            f"{ALGORITHM};linkage={LINKAGE};correction={self.correction.value};"
            f"max_distance={self.max_distance!r};min_members={self.min_members};"
            f"bound={self.partition_bound}"
        )


@dataclass(frozen=True)
class GroupMember:
    opinion_id: int
    similarity: float  # cosine to the group centroid, after correction


@dataclass(frozen=True)
class OpinionGroup:
    position: PositionValue
    members: tuple[GroupMember, ...]
    lineage_id: int | None  # None: a new lineage
    centroid: tuple[float, ...] = field(repr=False)  # unit length, after correction

    @property
    def member_ids(self) -> frozenset[int]:
        return frozenset(member.opinion_id for member in self.members)

    @property
    def first_opinion_id(self) -> int:
        return self.members[0].opinion_id


@dataclass(frozen=True)
class PartitionCounts:
    position: PositionValue
    grouped: int
    unassigned: int  # not in any group, beyond_bound included
    beyond_bound: int  # older than the partition bound, never clustered


@dataclass(frozen=True)
class GroupingResult:
    clustering_key: str
    groups: tuple[OpinionGroup, ...]
    retired_lineage_ids: tuple[int, ...]
    partitions: tuple[PartitionCounts, ...]

    def assignment(self) -> dict[int, int]:
        """Opinion ID -> index of its group in `groups`; unassigned Opinions are absent."""

        return {
            member.opinion_id: index
            for index, group in enumerate(self.groups)
            for member in group.members
        }


# Vector arithmetic ---------------------------------------------------------


def _unit_rows(matrix: np.ndarray) -> np.ndarray:
    """Each row scaled to unit length; a row with no direction becomes zero."""

    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    safe = np.where(norms > 0.0, norms, 1.0)
    return np.where(norms > 0.0, matrix / safe, 0.0)


def _unit(vector: np.ndarray) -> np.ndarray:
    return _unit_rows(vector[np.newaxis, :])[0]


# Validation ----------------------------------------------------------------


def _validated(opinions: Iterable[OpinionVector]) -> list[OpinionVector]:
    ordered = sorted(opinions, key=lambda opinion: opinion.opinion_id)
    dimension = None
    seen = set()
    for opinion in ordered:
        if opinion.opinion_id in seen:
            raise DuplicateOpinionError(f"Opinion {opinion.opinion_id} appears twice.")
        seen.add(opinion.opinion_id)
        PositionValue(opinion.position)
        if not opinion.vector:
            raise InvalidVectorError(f"Opinion {opinion.opinion_id} has an empty vector.")
        if not all(math.isfinite(value) for value in opinion.vector):
            raise InvalidVectorError(f"Opinion {opinion.opinion_id} has a non-finite value.")
        if not any(opinion.vector):
            raise InvalidVectorError(f"Opinion {opinion.opinion_id} has a zero vector.")
        if dimension is None:
            dimension = len(opinion.vector)
        elif len(opinion.vector) != dimension:
            raise DimensionMismatchError(
                f"Opinion {opinion.opinion_id} has {len(opinion.vector)} values, not {dimension}."
            )
    return ordered


def _validated_previous(previous: Iterable[PreviousPerspective]) -> list[PreviousPerspective]:
    ordered = sorted(previous, key=lambda perspective: perspective.lineage_id)
    lineages, members = set(), set()
    for perspective in ordered:
        PositionValue(perspective.position)
        if perspective.lineage_id in lineages:
            raise InvalidLineageError(f"Lineage {perspective.lineage_id} appears twice.")
        lineages.add(perspective.lineage_id)
        if overlap := members & perspective.member_ids:
            raise InvalidLineageError(f"Opinions {sorted(overlap)} are in two lineages.")
        if not perspective.member_ids:
            raise InvalidLineageError(f"Lineage {perspective.lineage_id} has no members.")
        members |= perspective.member_ids
    return ordered


# Clustering ----------------------------------------------------------------


def _clusters(vectors: np.ndarray, max_distance: float) -> list[list[int]]:
    """Average-linkage clusters (row indexes) whose merges are all within `max_distance`.

    Rows are ordered by Opinion ID, so a row index stands for its Opinion and
    a cluster is named by its smallest index. Nearest-neighbour chain over the
    full cosine-distance matrix, O(n^2) memory and time. Average linkage is
    reducible, so when a reciprocal nearest pair is farther than
    `max_distance`, neither end can ever merge within it: both are closed.
    Distances to a merged cluster follow Lance-Williams,
    d(k, i+j) = (n_i d(k, i) + n_j d(k, j)) / (n_i + n_j).
    Rows of zero vectors are at distance 1 from every other row.
    """

    count = len(vectors)
    distance = 1.0 - vectors @ vectors.T
    np.fill_diagonal(distance, np.inf)
    members = {index: [index] for index in range(count)}
    active = count
    closed: list[int] = []
    chain: list[int] = []

    def close(index: int) -> None:
        distance[index, :] = np.inf
        distance[:, index] = np.inf
        closed.append(index)

    while active:
        if not chain:
            chain.append(min(members.keys() - set(closed)))
        tip = chain[-1]
        if active == 1:
            close(tip)
            break
        previous = chain[-2] if len(chain) > 1 else None
        row = distance[tip]
        nearest = int(np.argmin(row))  # first, so smallest index, among equals
        nearest_distance = float(row[nearest])
        if previous is not None and row[previous] == nearest_distance:
            nearest = previous
        if nearest != previous:
            chain.append(nearest)
            continue
        del chain[-2:]
        if nearest_distance > max_distance:
            close(tip)
            close(nearest)
            active -= 2
            continue
        keep, drop = min(tip, nearest), max(tip, nearest)
        left, right = len(members[keep]), len(members[drop])
        merged = (left * distance[keep] + right * distance[drop]) / (left + right)
        distance[keep, :] = merged
        distance[:, keep] = merged
        distance[keep, keep] = np.inf
        distance[drop, :] = np.inf
        distance[:, drop] = np.inf
        members[keep].extend(members.pop(drop))
        active -= 1

    return sorted((sorted(members[cluster]) for cluster in closed), key=lambda group: group[0])


# Grouping ------------------------------------------------------------------


def _bounded(partition: list[OpinionVector], bound: int) -> list[OpinionVector]:
    recent = sorted(
        partition, key=lambda opinion: (opinion.recency, opinion.opinion_id), reverse=True
    )[:bound]
    return sorted(recent, key=lambda opinion: opinion.opinion_id)


def _corrected(
    unit: np.ndarray, partitions: list[np.ndarray], correction: TopicCorrection
) -> np.ndarray:
    """Corrected unit rows; `partitions` are the row indexes clustered per position."""

    if correction is TopicCorrection.NONE:
        return unit
    if correction is TopicCorrection.STORY_DIRECTION:
        direction = _unit(unit.mean(axis=0))
        return _unit_rows(unit - np.outer(unit @ direction, direction))
    corrected = unit.copy()
    for rows in partitions:
        if len(rows):
            corrected[rows] = _unit_rows(unit[rows] - unit[rows].mean(axis=0))
    return corrected


def _group(
    position: PositionValue, ids: list[int], vectors: np.ndarray, lineage_id: int | None
) -> OpinionGroup:
    centroid = _unit(vectors.mean(axis=0))
    members = tuple(
        GroupMember(opinion, float(value))
        for opinion, value in zip(ids, vectors @ centroid, strict=True)
    )
    return OpinionGroup(position, members, lineage_id, tuple(centroid.tolist()))


def _lineages(
    groups: list[tuple[PositionValue, list[int]]],
    previous: list[PreviousPerspective],
    min_jaccard: float,
) -> tuple[dict[int, int], tuple[int, ...]]:
    """New group index -> kept lineage ID, and the previous lineages left unclaimed."""

    threshold = Fraction(min_jaccard)
    candidates = []
    for index, (position, ids) in enumerate(groups):
        new = frozenset(ids)
        for perspective in previous:
            if perspective.position != position:
                continue
            union = len(new | perspective.member_ids)
            jaccard = Fraction(len(new & perspective.member_ids), union)
            if jaccard >= threshold:
                candidates.append((-jaccard, perspective.lineage_id, ids[0], index))
    kept: dict[int, int] = {}
    claimed: set[int] = set()
    for _, lineage_id, _, index in sorted(candidates):
        if index in kept or lineage_id in claimed:
            continue
        kept[index] = lineage_id
        claimed.add(lineage_id)
    retired = tuple(p.lineage_id for p in previous if p.lineage_id not in claimed)
    return kept, retired


def group_opinions(
    opinions: Iterable[OpinionVector],
    previous: Iterable[PreviousPerspective],
    parameters: GroupingParameters,
) -> GroupingResult:
    """Group one Story's eligible Opinions into Perspectives per position."""

    ordered = _validated(opinions)
    previous_ordered = _validated_previous(previous)
    row_of = {opinion.opinion_id: row for row, opinion in enumerate(ordered)}
    dimension = len(ordered[0].vector) if ordered else 1
    unit = _unit_rows(
        np.array([opinion.vector for opinion in ordered], dtype=np.float64).reshape(-1, dimension)
    )

    by_position: dict[PositionValue, list[OpinionVector]] = {p: [] for p in PositionValue}
    for opinion in ordered:
        by_position[PositionValue(opinion.position)].append(opinion)
    bounded = {
        position: [
            opinion.opinion_id for opinion in _bounded(partition, parameters.partition_bound)
        ]
        for position, partition in by_position.items()
    }
    partition_rows = {
        position: np.array([row_of[opinion] for opinion in ids], dtype=np.intp)
        for position, ids in bounded.items()
    }
    vectors = _corrected(unit, list(partition_rows.values()), parameters.correction)

    formed: list[tuple[PositionValue, list[int]]] = []
    counts = []
    for position in PositionValue:
        ids = bounded[position]
        clusters = _clusters(vectors[partition_rows[position]], parameters.max_distance)
        kept = [
            [ids[index] for index in cluster]
            for cluster in clusters
            if len(cluster) >= parameters.min_members
        ]
        formed.extend((position, cluster) for cluster in kept)
        grouped = sum(len(cluster) for cluster in kept)
        counts.append(
            PartitionCounts(
                position=position,
                grouped=grouped,
                unassigned=len(by_position[position]) - grouped,
                beyond_bound=len(by_position[position]) - len(ids),
            )
        )

    kept_lineages, retired = _lineages(formed, previous_ordered, parameters.lineage_min_jaccard)
    groups = tuple(
        _group(
            position,
            ids,
            vectors[np.array([row_of[opinion] for opinion in ids], dtype=np.intp)],
            kept_lineages.get(index),
        )
        for index, (position, ids) in enumerate(formed)
    )
    return GroupingResult(
        clustering_key=parameters.clustering_key,
        groups=groups,
        retired_lineage_ids=retired,
        partitions=tuple(counts),
    )
