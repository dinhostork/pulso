"""Turn a reader's signals into the entries of a profile (#138). Pure: values in, entries out.

At most `MAX_STORY_SIGNALS` Story signals are kept, the strongest after ageing.
Every signal ages with the same half-life, so the time of the build changes no
choice: building again from the same signals always gives the same entries.
"""

import hashlib
import json
import math
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import datetime

from .affinity import AffinityParameters
from .areas import InterestArea
from .profiles import STORY_KINDS, ProfileEntryKind
from .signals import LONG_READ_WEIGHT, OPEN_WEIGHT, STRONG_WEIGHT

BUILDER_VERSION = "profile-v1"
MAX_STORY_SIGNALS = 50
#: An area does not age and its influence is a ranking parameter, not evidence.
AREA_WEIGHT = 1.0
HALF_LIFE_DAYS = AffinityParameters().evidence_half_life_days


@dataclass(frozen=True)
class StoryEntry:
    kind: ProfileEntryKind
    story_id: int
    base_weight: float
    evidence_at: datetime


@dataclass(frozen=True)
class ProfileEntries:
    #: In the fixed order of `InterestArea`.
    areas: tuple[InterestArea, ...] = ()
    #: By kind, then Story.
    stories: tuple[StoryEntry, ...] = ()


def profile_key(**limits: int) -> str:
    """Identifies the builder, its weights and the caller's signal windows."""

    content = json.dumps(
        [
            MAX_STORY_SIGNALS,
            HALF_LIFE_DAYS,
            [AREA_WEIGHT, STRONG_WEIGHT, LONG_READ_WEIGHT, OPEN_WEIGHT],
            limits,
        ],
        sort_keys=True,
    )
    return f"{BUILDER_VERSION}:{hashlib.sha256(content.encode()).hexdigest()[:16]}"


def _aged_strength(entry: StoryEntry) -> float:
    """The logarithm of the aged weight, up to a constant that is equal for every entry."""

    return math.log2(entry.base_weight) + entry.evidence_at.timestamp() / 86400 / HALF_LIFE_DAYS


def _preference(entry: StoryEntry) -> tuple:
    return (-_aged_strength(entry), STORY_KINDS.index(entry.kind), -entry.story_id)


def build_entries(areas: Collection[InterestArea], signals: Iterable[StoryEntry]) -> ProfileEntries:
    """One entry for each chosen area, and for each kept kind of signal and Story."""

    best: dict[tuple, StoryEntry] = {}
    for signal in sorted(signals, key=_preference):
        best.setdefault((signal.kind, signal.story_id), signal)
    kept = list(best.values())[:MAX_STORY_SIGNALS]
    return ProfileEntries(
        areas=tuple(area for area in InterestArea if area in areas),
        stories=tuple(sorted(kept, key=lambda item: (STORY_KINDS.index(item.kind), item.story_id))),
    )
