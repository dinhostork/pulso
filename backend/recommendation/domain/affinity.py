"""How close each candidate is to a reader's signals (#135). Pure: values in, arrays out.

Similarities are cosines after subtracting the mean candidate (ADR-0020). Each
kind of signal gives one affinity, so several interests never blend into one
average. A candidate is never compared with itself.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from .area_affinity import directions, unit_mean
from .areas import InterestArea
from .profiles import STORY_KINDS, ProfileEntryKind
from .signals import Candidate, ReaderSignals

KINDS = (ProfileEntryKind.AREA, *STORY_KINDS)
_AREAS = tuple(InterestArea)


@dataclass(frozen=True)
class AffinityParameters:
    min_centred_candidates: int = 30
    evidence_half_life_days: float = 30
    #: Affinity of one kind is the mean of this many closest signals.
    closest_signals: int = 2
    area_weight: float = 0.8
    #: Signals at least this strong make their nearest area one of the reader's interests.
    interest_weight: float = 0.7


@dataclass(frozen=True, eq=False)
class Affinities:
    """One row for each candidate. A candidate without a vector has zeros."""

    #: Columns follow `KINDS`.
    by_kind: np.ndarray
    #: The highest plain similarity to one signal of each kind, before weights and
    #: age; -inf without one. Columns follow `KINDS`.
    closest: np.ndarray
    #: The chosen area closest to each candidate, or None without chosen areas.
    chosen_area: tuple[InterestArea | None, ...]
    #: An internal estimate, used for diversity and exploration only; never sent.
    nearest_area: tuple[InterestArea | None, ...]
    #: Similarity to the closest dismissed Story, from 0 to 1.
    dismissed: np.ndarray
    #: The highest plain similarity to any signal, chosen area or dismissal.
    closeness: np.ndarray
    has_vector: np.ndarray
    #: Chosen areas, and the nearest areas of strong signals.
    interests: frozenset[InterestArea]
    #: Whether any signal could be compared at all.
    usable: bool


def decay(ages: np.ndarray, half_life: float) -> np.ndarray:
    """1 now, 0.5 after one half-life. A time in the future counts as now."""

    return 0.5 ** (np.maximum(ages, 0) / half_life)


def _mean_of_closest(values: np.ndarray, count: int) -> np.ndarray:
    """The mean of the highest `count` values of each row, ignoring -inf."""

    top = -np.sort(-values, axis=1)[:, :count]
    known = np.isfinite(top)
    total = np.where(known, top, 0).sum(axis=1)
    return np.divide(total, known.sum(axis=1), out=np.zeros(len(values)), where=known.any(axis=1))


def affinities(
    candidates: Sequence[Candidate],
    reader: ReaderSignals,
    areas: np.ndarray | None,
    *,
    now: datetime,
    parameters: AffinityParameters,
) -> Affinities:
    """Compare candidates with signals. `areas` has one row for each `InterestArea`."""

    count = len(candidates)
    has_vector = np.array([item.vector is not None for item in candidates], dtype=bool)
    by_kind = np.zeros((count, len(KINDS)))
    closest = np.full((count, len(KINDS)), -np.inf)
    dismissed, closeness = np.zeros(count), np.full(count, -np.inf)
    chosen: list[InterestArea | None] = [None] * count
    nearest: list[InterestArea | None] = [None] * count
    interests = set(reader.areas) if areas is not None else set()
    signals = sorted(
        (item for item in reader.stories if item.vector is not None),
        key=lambda item: (item.kind, item.story_id),
    )
    usable = bool(has_vector.any()) and bool(signals or interests)
    if has_vector.any():
        rows = np.flatnonzero(has_vector)
        vectors = np.array([candidates[row].vector for row in rows], dtype=np.float64)
        ids = np.array([candidates[row].story_id for row in rows])
        mean = unit_mean(vectors) if len(rows) >= parameters.min_centred_candidates else None
        stories = directions(vectors, mean)
        near = np.full(len(rows), -np.inf)

        if areas is not None:
            references = directions(areas, mean)
            similar = stories @ references.T
            for row, best in zip(rows, similar.argmax(axis=1), strict=True):
                nearest[row] = _AREAS[best]
            if reader.areas:
                columns = [place for place, area in enumerate(_AREAS) if area in reader.areas]
                best = similar[:, columns].argmax(axis=1)
                highest = similar[:, columns].max(axis=1)
                for row, place in zip(rows, best, strict=True):
                    chosen[row] = _AREAS[columns[place]]
                column = KINDS.index(ProfileEntryKind.AREA)
                by_kind[rows, column] = highest * parameters.area_weight
                closest[rows, column] = highest
                near = np.maximum(near, highest)

        if signals:
            targets = directions([item.vector for item in signals], mean)
            similar = stories @ targets.T
            same = ids[:, None] == np.array([item.story_id for item in signals])[None, :]
            similar[same] = -np.inf
            near = np.maximum(near, similar.max(axis=1))
            ages = np.array([(now - item.evidence_at).total_seconds() / 86400 for item in signals])
            strength = np.array([item.weight for item in signals]) * decay(
                ages, parameters.evidence_half_life_days
            )
            kinds = np.array([item.kind.value for item in signals])
            for column, kind in enumerate(KINDS):
                mine = kinds == kind.value
                if mine.any():
                    closest[rows, column] = similar[:, mine].max(axis=1)
                    by_kind[rows, column] = _mean_of_closest(
                        similar[:, mine] * strength[mine], parameters.closest_signals
                    )
            if areas is not None:
                for item, best in zip(
                    signals, (targets @ references.T).argmax(axis=1), strict=True
                ):
                    if item.weight >= parameters.interest_weight:
                        interests.add(_AREAS[best])

        unwanted = [item.vector for item in reader.dismissals if item.vector is not None]
        if unwanted:
            similar = (stories @ directions(unwanted, mean).T).max(axis=1)
            dismissed[rows] = np.clip(similar, 0, 1)
            near = np.maximum(near, similar)
        closeness[rows] = near
    return Affinities(
        by_kind=by_kind,
        closest=closest,
        chosen_area=tuple(chosen),
        nearest_area=tuple(nearest),
        dismissed=dismissed,
        closeness=closeness,
        has_vector=has_vector,
        interests=frozenset(interests),
        usable=usable,
    )
