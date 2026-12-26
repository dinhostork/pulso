"""What the ranking rule receives: plain values, without an account ID (#135).

The caller passes only signals that still count: inside their window, after the
last reset, and with vectors of the same model as the candidates.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from types import MappingProxyType

from .areas import InterestArea
from .profiles import ProfileEntryKind

# How much one piece of evidence says about interest, before it ages.
STRONG_WEIGHT = 1.0
LONG_READ_WEIGHT = 0.7
OPEN_WEIGHT = 0.35


def reading_weight(*, long_read: bool, source_opened: bool) -> float:
    """The weight of a READ signal. A short read counts as a plain open, never against."""

    return LONG_READ_WEIGHT if long_read or source_opened else OPEN_WEIGHT


@dataclass(frozen=True)
class Candidate:
    story_id: int
    created_at: datetime
    published_at: datetime
    source_ids: tuple[int, ...]
    vector: Sequence[float] | None


@dataclass(frozen=True)
class StorySignal:
    """A Story the reader saved, discussed or read. Without a vector it has no effect on order."""

    kind: ProfileEntryKind
    story_id: int
    weight: float
    evidence_at: datetime
    vector: Sequence[float] | None


@dataclass(frozen=True)
class Dismissal:
    story_id: int
    vector: Sequence[float] | None


@dataclass(frozen=True)
class ReaderSignals:
    areas: tuple[InterestArea, ...] = ()
    stories: tuple[StorySignal, ...] = ()
    dismissals: tuple[Dismissal, ...] = ()
    #: Story -> For you sessions in which its card was exposed.
    exposures: Mapping[int, int] = field(default_factory=lambda: MappingProxyType({}))
