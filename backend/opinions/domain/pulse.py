"""The Pulse distribution: exact counts and largest-remainder integer percentages (ADR-0017)."""

from collections.abc import Mapping
from dataclasses import dataclass

from .lifecycle import PositionValue

# Fixed response order, which is also the tie-break order for the remaining points.
PULSE_ORDER = (
    PositionValue.SUPPORT,
    PositionValue.OPPOSE,
    PositionValue.PARTIAL,
    PositionValue.UNDECIDED,
)


@dataclass(frozen=True)
class PulseEntry:
    position: PositionValue
    count: int
    percent: int | None


@dataclass(frozen=True)
class PulseDistribution:
    participant_count: int
    percentages_shown: bool
    entries: tuple[PulseEntry, ...]


def pulse_distribution(
    counts: Mapping[PositionValue, int], *, min_participants: int
) -> PulseDistribution:
    """Four entries in PULSE_ORDER; percentages sum to 100, or are all None below the minimum.

    Floors are taken first; the remaining points go to the largest remainders,
    ties broken in PULSE_ORDER. Positions absent from `counts` count 0.
    """

    ordered = [counts.get(position, 0) for position in PULSE_ORDER]
    if any(count < 0 for count in ordered):
        raise ValueError("Position counts cannot be negative.")
    total = sum(ordered)
    shown = total > 0 and total >= min_participants
    percents: list[int | None] = [None] * len(PULSE_ORDER)
    if shown:
        floors = [count * 100 // total for count in ordered]
        by_remainder = sorted(
            range(len(PULSE_ORDER)), key=lambda index: (-(ordered[index] * 100 % total), index)
        )
        for index in by_remainder[: 100 - sum(floors)]:
            floors[index] += 1
        percents = list(floors)
    return PulseDistribution(
        participant_count=total,
        percentages_shown=shown,
        entries=tuple(
            PulseEntry(position, count, percent)
            for position, count, percent in zip(PULSE_ORDER, ordered, percents, strict=True)
        ),
    )
