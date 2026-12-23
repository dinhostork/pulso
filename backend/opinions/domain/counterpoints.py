"""Link Perspectives of different positions that address the same point (#96).

Pure and deterministic. A counterpoint claims only "a view on the same point
from people who hold another position" (ADR-0018). Similarity of centroids is
a weak sign of that, so a link also needs mutual choice: each Perspective is
the other's best counterpoint. See docs/architecture/opinion-engine.md,
"Counterpoints".
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from .lifecycle import PositionValue

ALGORITHM = "mutual-centroid@1"

# Positions a Perspective may link to, as tiers in order of preference: a later
# tier counts only when nothing in the earlier ones is similar enough.
_TIERS = {
    PositionValue.SUPPORT: ((PositionValue.OPPOSE,), (PositionValue.PARTIAL,)),
    PositionValue.OPPOSE: ((PositionValue.SUPPORT,), (PositionValue.PARTIAL,)),
    PositionValue.PARTIAL: ((PositionValue.SUPPORT, PositionValue.OPPOSE),),
    PositionValue.UNDECIDED: (),
}


@dataclass(frozen=True)
class Candidate:
    """One Perspective of the generation being built."""

    position: PositionValue
    centroid: tuple[float, ...]  # unit length, after topic correction
    lineage_id: int | None  # None: a new lineage


@dataclass(frozen=True)
class Counterpoint:
    """A directed link between two candidates, by index."""

    source: int
    target: int
    similarity: float


def counterpoint_key(min_similarity: float) -> str:
    """What decides which counterpoints exist; part of the stored clustering key."""

    if not (math.isfinite(min_similarity) and -1.0 <= min_similarity <= 1.0):
        raise ValueError("The minimum similarity must be within -1 and 1.")
    return f"counterpoint={ALGORITHM};min_similarity={min_similarity!r}"


def best_target(
    source: int, candidates: Sequence[Candidate], similarity: np.ndarray, min_similarity: float
) -> int | None:
    """The preferred counterpoint of one candidate, whatever that one prefers.

    Ties go to the lower lineage ID. New lineages have no ID yet: they come
    after the kept ones in candidate order, the order their IDs are assigned.
    """

    for tier in _TIERS[PositionValue(candidates[source].position)]:
        qualifying = [
            (-similarity[source, index], other.lineage_id is None, other.lineage_id or 0, index)
            for index, other in enumerate(candidates)
            if other.position in tier and similarity[source, index] >= min_similarity
        ]
        if qualifying:
            return min(qualifying)[-1]
    return None


def centroid_similarities(candidates: Sequence[Candidate]) -> np.ndarray:
    centroids = np.array([candidate.centroid for candidate in candidates], dtype=np.float64)
    return centroids @ centroids.T


def link_counterpoints(
    candidates: Sequence[Candidate], min_similarity: float
) -> tuple[Counterpoint, ...]:
    """At most one counterpoint per candidate, ordered by source.

    Links come in pairs, one in each direction.
    """

    if not candidates:
        return ()
    similarity = centroid_similarities(candidates)
    best = [
        best_target(index, candidates, similarity, min_similarity)
        for index in range(len(candidates))
    ]
    return tuple(
        Counterpoint(source, target, float(similarity[source, target]))
        for source, target in enumerate(best)
        if target is not None and best[target] == source
    )
