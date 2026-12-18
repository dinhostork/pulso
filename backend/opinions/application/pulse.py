"""The live Pulse read (#87): an exact count of a Story's ACTIVE Positions (ADR-0017).

There is no counter, cache or snapshot table: each read groups the Story's
ACTIVE Positions through the `(story, state, value)` index inside one short
REPEATABLE READ, READ ONLY transaction, so the Pulse cannot drift from the
Positions it summarizes.
"""

from django.conf import settings
from django.db.models import Count

from news.application.story_read import StoryUnavailable, story_participation_state
from opinions.application.discussion_read import _discussion_snapshot
from opinions.domain.lifecycle import PositionState
from opinions.domain.pulse import pulse_distribution
from opinions.models import Position


def active_position_counts(story_id: int):
    """`(value, count)` rows of the Story's ACTIVE Positions.

    COUNT(*) reads nothing outside the `(story, state, value)` index, so the
    grouped count can be an index-only scan.
    """

    return (
        Position.objects.filter(story_id=story_id, state=PositionState.ACTIVE)
        .order_by()
        .values("value")
        .annotate(count=Count("*"))
        .values_list("value", "count")
    )


def pulse_for_viewer(*, story_id: int, viewer_id: int) -> dict:
    """The Story's Pulse; `viewer` holds only the viewer's own ACTIVE or SUSPENDED Position.

    Raises `StoryNotFound` for an unknown Story and `StoryUnavailable` for an
    archived one.
    """

    with _discussion_snapshot():
        if story_participation_state(story_id) != "AVAILABLE":
            raise StoryUnavailable()
        counts = dict(active_position_counts(story_id))
        own = (
            Position.objects.filter(
                story_id=story_id,
                user_id=viewer_id,
                state__in=(PositionState.ACTIVE, PositionState.SUSPENDED),
            )
            .values_list("value", flat=True)
            .first()
        )
    distribution = pulse_distribution(
        counts, min_participants=settings.OPINIONS_PULSE_MIN_PARTICIPANTS
    )
    return {
        "story_id": str(story_id),
        "participant_count": distribution.participant_count,
        "percentages_shown": distribution.percentages_shown,
        "distribution": [
            {"position": entry.position.value, "count": entry.count, "percent": entry.percent}
            for entry in distribution.entries
        ],
        "viewer": {"position": own},
    }
