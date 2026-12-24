"""What Recommendation may read from Opinions (#132, ADR-0008): joined discussions.

Only that the account joined, and when it first declared its current Position.
The position value, its last change, texts, replies, marks and Perspectives have
no way out through here. `declared_at` does not move when a position is edited,
so an edit cannot refresh the signal and leak the change into the ranking.
"""

from dataclasses import dataclass
from datetime import datetime

from opinions.domain.lifecycle import PositionState
from opinions.models import Position


@dataclass(frozen=True)
class JoinedDiscussion:
    story_id: int
    declared_at: datetime


def participated_story_ids(
    *, user_id: int, since: datetime, limit: int
) -> tuple[JoinedDiscussion, ...]:
    """Stories where the account has an ACTIVE Position, latest declaration first."""

    rows = Position.objects.filter(
        user_id=user_id, state=PositionState.ACTIVE, declared_at__gte=since
    )
    return tuple(
        JoinedDiscussion(story_id, declared_at)
        for story_id, declared_at in rows.order_by("-declared_at", "-story_id").values_list(
            "story_id", "declared_at"
        )[:limit]
    )
