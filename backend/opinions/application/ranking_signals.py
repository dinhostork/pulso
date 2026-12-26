"""What Recommendation may read from Opinions (#132, ADR-0008): joined discussions.

Only that the account joined, and when it first declared its current Position.
The position value, its last change, texts, replies, marks and Perspectives have
no way out through here. `declared_at` does not move when a position is edited,
so an edit cannot refresh the signal and leak the change into the ranking.
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib.postgres.aggregates import StringAgg
from django.db.models import TextField, Value
from django.db.models.functions import MD5, Cast, Concat

from opinions.domain.lifecycle import PositionState
from opinions.models import Position


@dataclass(frozen=True)
class JoinedDiscussion:
    story_id: int
    declared_at: datetime


def _joined(user_id: int, since: datetime):
    return Position.objects.filter(
        user_id=user_id, state=PositionState.ACTIVE, declared_at__gte=since
    )


def participated_story_ids(
    *, user_id: int, since: datetime, limit: int
) -> tuple[JoinedDiscussion, ...]:
    """Stories where the account has an ACTIVE Position, latest declaration first."""

    rows = _joined(user_id, since)
    return tuple(
        JoinedDiscussion(story_id, declared_at)
        for story_id, declared_at in rows.order_by("-declared_at", "-story_id").values_list(
            "story_id", "declared_at"
        )[:limit]
    )


def participation_digest(*, user_id: int, since: datetime) -> str | None:
    """Changes whenever `participated_story_ids` would; None without any.

    It covers what that interface returns and nothing else, so editing a
    position does not change it.
    """

    identity = StringAgg(
        Concat(Cast("pk", TextField()), Value("@", TextField()), Cast("declared_at", TextField())),
        ",",
        order_by="pk",
    )
    return _joined(user_id, since).aggregate(digest=MD5(identity))["digest"]
