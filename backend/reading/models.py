"""Private reading intent and short-retention exposure telemetry."""

from django.conf import settings
from django.db import models
from django.db.models import Q

#: Upper bound of a rendered zero-based feed position (validated in #43).
MAX_IMPRESSION_POSITION = 100_000


class Bookmark(models.Model):
    """One account's durable intent to save one Story."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bookmarks",
    )
    story = models.ForeignKey(
        "news.Story",
        on_delete=models.PROTECT,
        related_name="bookmarks",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "story"],
                name="reading_bookmark_user_story_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-created_at", "-id"],
                name="reading_saved_order_idx",
            ),
        ]


class FeedImpression(models.Model):
    """One account's client-reported qualified exposure of a Story card (ADR-0012).

    Rows are accepted once and never updated. `story` is nulled by a rare hard
    Story deletion (ADR-0011); `original_story_id` keeps the reported identity
    and, unlike the nullable relation, stays part of the exposure key.
    """

    class Surface(models.TextChoices):
        HOME_FEED = "HOME_FEED"  # Latest
        FOR_YOU_FEED = "FOR_YOU_FEED"

    # The unique constraints below lead with `user`, so they already serve
    # account deletion; a separate single-column index would only cost writes.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_impressions",
        db_index=False,
    )
    story = models.ForeignKey(
        "news.Story",
        on_delete=models.SET_NULL,
        null=True,
        related_name="feed_impressions",
    )
    original_story_id = models.BigIntegerField()
    event_id = models.UUIDField()
    feed_session_id = models.UUIDField()
    position = models.PositiveIntegerField()
    surface = models.CharField(max_length=16, choices=Surface.choices)
    policy_version = models.PositiveSmallIntegerField()
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "event_id"],
                name="reading_impression_user_event_unique",
            ),
            models.UniqueConstraint(
                fields=["user", "feed_session_id", "original_story_id"],
                name="reading_impression_exposure_unique",
            ),
            models.CheckConstraint(
                condition=Q(story__isnull=True) | Q(story=models.F("original_story_id")),
                name="reading_impression_story_is_original",
            ),
            models.CheckConstraint(
                condition=Q(original_story_id__gt=0),
                name="reading_impression_original_story_positive",
            ),
            models.CheckConstraint(
                condition=Q(position__lte=MAX_IMPRESSION_POSITION),
                name="reading_impression_position_bounded",
            ),
            models.CheckConstraint(
                condition=Q(surface__in=["HOME_FEED", "FOR_YOU_FEED"]),
                name="reading_impression_surface_valid",
            ),
            models.CheckConstraint(
                condition=Q(policy_version__gte=1),
                name="reading_impression_policy_version_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["received_at"], name="reading_impr_received_idx"),
        ]


class ReadingEvent(models.Model):
    """One account's client-reported reading fact, kept for 30 days (ADR-0019).

    Rows are accepted once and never updated. They hold no exact time, URL or
    text. Relations have no reverse accessor and cascade, so a private event
    never blocks Story or Article cleanup.
    """

    class Kind(models.TextChoices):
        STORY_OPENED = "STORY_OPENED"
        STORY_READ = "STORY_READ"
        SOURCE_OPENED = "SOURCE_OPENED"

    class DurationBucket(models.TextChoices):
        UNDER_10S = "UNDER_10S"
        FROM_10_TO_30S = "FROM_10_TO_30S"
        FROM_30_TO_120S = "FROM_30_TO_120S"
        OVER_120S = "OVER_120S"

    # Every unique constraint leads with `user`, so account reads and erasure
    # need no separate index.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", db_index=False
    )
    story = models.ForeignKey("news.Story", on_delete=models.CASCADE, related_name="+")
    article = models.ForeignKey(
        "news.Article", on_delete=models.CASCADE, null=True, related_name="+"
    )
    event_id = models.UUIDField()
    reading_session_id = models.UUIDField()
    kind = models.CharField(max_length=16, choices=Kind.choices)
    duration_bucket = models.CharField(max_length=16, choices=DurationBucket.choices, null=True)
    policy_version = models.PositiveSmallIntegerField()
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "event_id"], name="reading_event_user_event_unique"
            ),
            # One open and one read for each session, and one open for each source.
            models.UniqueConstraint(
                fields=["user", "reading_session_id", "story", "kind"],
                condition=Q(article__isnull=True),
                name="reading_event_session_kind_unique",
            ),
            models.UniqueConstraint(
                fields=["user", "reading_session_id", "story", "article"],
                condition=Q(article__isnull=False),
                name="reading_event_session_article_unique",
            ),
            models.CheckConstraint(
                condition=Q(kind="STORY_OPENED", duration_bucket__isnull=True, article__isnull=True)
                | Q(
                    kind="STORY_READ",
                    # A null bucket alone would make this check unknown, and so pass.
                    duration_bucket__isnull=False,
                    duration_bucket__in=[
                        "UNDER_10S",
                        "FROM_10_TO_30S",
                        "FROM_30_TO_120S",
                        "OVER_120S",
                    ],
                    article__isnull=True,
                )
                | Q(kind="SOURCE_OPENED", duration_bucket__isnull=True, article__isnull=False),
                name="reading_event_kind_fields_valid",
            ),
            models.CheckConstraint(
                condition=Q(policy_version__gte=1), name="reading_event_policy_version_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["received_at"], name="reading_event_received_idx"),
        ]
