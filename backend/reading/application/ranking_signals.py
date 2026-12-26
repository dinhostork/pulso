"""What Recommendation may read from Reading (#132), for one account at a time.

`since` is inclusive and uses the time a thing happened, so a report from before
a reset that arrives late does not count. HOME_FEED impressions are never read.
"""

from dataclasses import dataclass
from datetime import datetime

from django.contrib.postgres.aggregates import StringAgg
from django.db.models import Case, Count, IntegerField, Max, TextField, Value, When
from django.db.models.functions import MD5, Cast

from reading.models import Bookmark, FeedImpression, ReadingEvent

_BUCKETS = ReadingEvent.DurationBucket


@dataclass(frozen=True)
class SavedStory:
    story_id: int
    saved_at: datetime


@dataclass(frozen=True)
class ReadingEvidence:
    """What the account did with one Story, over all its reading sessions."""

    story_id: int
    opened: bool
    #: The longest single read, or None when no reading time was reported.
    longest_read: ReadingEvent.DurationBucket | None
    source_opened: bool
    latest_at: datetime


@dataclass(frozen=True)
class StoryExposure:
    story_id: int
    #: Distinct For you feed sessions in which the card was exposed.
    sessions: int


def saved_stories(*, user_id: int, since: datetime, limit: int) -> tuple[SavedStory, ...]:
    """The account's bookmarks, latest first."""

    rows = Bookmark.objects.filter(user_id=user_id, created_at__gte=since)
    return tuple(
        SavedStory(story_id, saved_at)
        for story_id, saved_at in rows.order_by("-created_at", "-pk").values_list(
            "story_id", "created_at"
        )[:limit]
    )


def reading_evidence(*, user_id: int, since: datetime, limit: int) -> tuple[ReadingEvidence, ...]:
    """One row for each Story the account opened or read, latest first."""

    # The buckets are declared from the shortest to the longest.
    place = Case(
        *(When(duration_bucket=value, then=Value(i)) for i, value in enumerate(_BUCKETS.values)),
        output_field=IntegerField(),
    )
    rows = (
        ReadingEvent.objects.filter(user_id=user_id, occurred_at__gte=since)
        .values("story_id")
        .annotate(
            opened=Count(Case(When(kind=ReadingEvent.Kind.STORY_OPENED, then=1))),
            longest=Max(place),
            sources=Count("article_id"),
            latest_at=Max("occurred_at"),
        )
        .order_by("-latest_at", "-story_id")[:limit]
    )
    return tuple(
        ReadingEvidence(
            story_id=row["story_id"],
            opened=row["opened"] > 0,
            longest_read=None if row["longest"] is None else list(_BUCKETS)[row["longest"]],
            source_opened=row["sources"] > 0,
            latest_at=row["latest_at"],
        )
        for row in rows
    )


def for_you_exposures(*, user_id: int, since: datetime, limit: int) -> tuple[StoryExposure, ...]:
    """How often each Story was exposed on For you, most often first."""

    rows = (
        FeedImpression.objects.filter(
            user_id=user_id,
            surface=FeedImpression.Surface.FOR_YOU_FEED,
            occurred_at__gte=since,
            story__isnull=False,
        )
        .values("story_id")
        .annotate(sessions=Count("feed_session_id", distinct=True))
        .order_by("-sessions", "-story_id")[:limit]
    )
    return tuple(StoryExposure(row["story_id"], row["sessions"]) for row in rows)


def _identity_digest(rows) -> str | None:
    """Identifies a set of rows that are never updated; None when there are none."""

    identity = StringAgg(Cast("pk", TextField()), ",", order_by="pk")
    return rows.aggregate(digest=MD5(identity))["digest"]


def saved_stories_digest(*, user_id: int, since: datetime) -> str | None:
    """Changes whenever `saved_stories` would; carries no Story or time."""

    return _identity_digest(Bookmark.objects.filter(user_id=user_id, created_at__gte=since))


def reading_evidence_digest(*, user_id: int, since: datetime) -> str | None:
    """Changes whenever `reading_evidence` would; carries no Story, kind or time."""

    return _identity_digest(ReadingEvent.objects.filter(user_id=user_id, occurred_at__gte=since))
