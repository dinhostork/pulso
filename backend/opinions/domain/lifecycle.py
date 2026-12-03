"""State names and allowed transitions for the Opinion Core."""

from enum import StrEnum
from types import MappingProxyType


class PositionValue(StrEnum):
    SUPPORT = "SUPPORT"
    OPPOSE = "OPPOSE"
    PARTIAL = "PARTIAL"
    UNDECIDED = "UNDECIDED"


class PositionState(StrEnum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    WITHDRAWN = "WITHDRAWN"


class PositionEventKind(StrEnum):
    DECLARED = "DECLARED"
    CHANGED = "CHANGED"
    SUSPENDED = "SUSPENDED"
    REINSTATED = "REINSTATED"
    WITHDRAWN = "WITHDRAWN"


class ContentState(StrEnum):
    PUBLISHED = "PUBLISHED"
    REMOVED = "REMOVED"
    DELETED = "DELETED"


CONTENT_TRANSITIONS = MappingProxyType(
    {
        ContentState.PUBLISHED: frozenset({ContentState.REMOVED, ContentState.DELETED}),
        ContentState.REMOVED: frozenset({ContentState.PUBLISHED, ContentState.DELETED}),
        ContentState.DELETED: frozenset(),
    }
)

POSITION_TRANSITIONS = MappingProxyType(
    {
        PositionState.ACTIVE: frozenset({PositionState.SUSPENDED, PositionState.WITHDRAWN}),
        PositionState.SUSPENDED: frozenset({PositionState.ACTIVE, PositionState.WITHDRAWN}),
        PositionState.WITHDRAWN: frozenset({PositionState.ACTIVE}),
    }
)
