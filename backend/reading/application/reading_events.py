"""Bounded, idempotent ReadingEvent storage, retention and erasure (ADR-0019).

Reading owns the rows. Whether an account may store any is a Recommendation
preference, so `recommendation` serves the endpoint, checks the preference
under a lock and calls `store_reading_events` in the same transaction. Nothing
else may store these events.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from news.models import Article, Story
from reading.application.event_batches import (
    MAX_BODY_BYTES,
    EventBatchInvalid,
    EventOutcome,
    EventReader,
    PruneResult,
    ReportedEvent,
    cutoff_before,
    outcome_counts,
    prune_received_before,
    store_events,
    validate_batch,
)
from reading.models import FeedImpression, ReadingEvent

__all__ = ["MAX_BODY_BYTES", "EventBatchInvalid", "EventOutcome", "outcome_counts"]

EVENT_FIELDS = frozenset(
    {
        "event_id",
        "kind",
        "story_id",
        "reading_session_id",
        "duration_bucket",
        "article_id",
        "policy_version",
        "occurred_at",
    }
)
UNIQUE_CONSTRAINTS = {
    "reading_event_user_event_unique",
    "reading_event_session_kind_unique",
    "reading_event_session_article_unique",
}
logger = logging.getLogger("pulso.reading.events")


@dataclass(frozen=True)
class ErasedReadingHistory:
    reading_events: int
    for_you_impressions: int


def _now() -> datetime:
    """The server clock; tests replace this function instead of sleeping."""

    return timezone.now()


def _read_event(reader: EventReader, value: dict) -> ReportedEvent:
    Kind = ReadingEvent.Kind
    kind, bucket, article_id = value["kind"], value["duration_bucket"], None
    if kind not in Kind.values:
        reader.fail("kind", f"Must be one of {', '.join(Kind.values)}.")
    else:
        buckets = ReadingEvent.DurationBucket.values
        if kind == Kind.STORY_READ and bucket not in buckets:
            reader.fail("duration_bucket", f"Must be one of {', '.join(buckets)}.")
        elif kind != Kind.STORY_READ and bucket is not None:
            reader.fail("duration_bucket", "Must be null for this kind.")
        if kind == Kind.SOURCE_OPENED:
            article_id = reader.product_id("article_id")
        elif value["article_id"] is not None:
            reader.fail("article_id", "Must be null for this kind.")
    return ReportedEvent(
        wire_event_id=value["event_id"],
        event_id=reader.uuid("event_id"),
        reported={
            "kind": kind,
            "story_id": reader.product_id("story_id"),
            "reading_session_id": reader.uuid("reading_session_id"),
            "duration_bucket": bucket,
            "article_id": article_id,
            "policy_version": reader.policy_version(),
            "occurred_at": reader.occurred_at(),
        },
    )


def validate_reading_events(data) -> tuple[ReportedEvent, ...]:
    """Check a parsed request body without reading or writing any row."""

    return validate_batch(data, now=_now(), fields=EVENT_FIELDS, read=_read_event)


def _known(model, events, name: str) -> set[int]:
    ids = {event.reported[name] for event in events} - {None}
    return set(model.objects.filter(pk__in=ids).values_list("pk", flat=True)) if ids else set()


def store_reading_events(*, user, events: tuple[ReportedEvent, ...]) -> tuple[EventOutcome, ...]:
    """Store each new event once. The caller holds the lock on the account's preference.

    An Article only has to exist: it may have moved to another Story between the
    reader opening it and this delivery.
    """

    stories = _known(Story, events, "story_id")
    articles = _known(Article, events, "article_id")

    def missing(event: ReportedEvent) -> str | None:
        if event.reported["story_id"] not in stories:
            return "story_not_found"
        article_id = event.reported["article_id"]
        return None if article_id is None or article_id in articles else "article_not_found"

    return store_events(
        ReadingEvent,
        user=user,
        events=events,
        received_at=_now(),
        unique_constraints=UNIQUE_CONSTRAINTS,
        missing=missing,
    )


def retention_cutoff() -> datetime:
    """The receipt time before which events are past retention."""

    return cutoff_before(_now(), settings.READING_EVENT_RETENTION_DAYS)


def prune_reading_events(
    *, cutoff: datetime, batch_size: int, max_batches: int | None = None, apply: bool = False
) -> PruneResult:
    """Count, and with `apply` delete, events received before one fixed cutoff."""

    return prune_received_before(
        ReadingEvent,
        cutoff=cutoff,
        batch_size=batch_size,
        max_batches=max_batches,
        apply=apply,
        logger=logger,
        message="Reading event retention completed",
        operation="reading_event_prune",
    )


def rows_past_retention(*, grace: timedelta) -> dict[str, int]:
    """Rows that the hourly pruning should have deleted more than `grace` ago."""

    now = _now() - grace
    return {
        "reading_events": ReadingEvent.objects.filter(
            received_at__lt=cutoff_before(now, settings.READING_EVENT_RETENTION_DAYS)
        ).count(),
        "feed_impressions": FeedImpression.objects.filter(
            received_at__lt=cutoff_before(now, settings.READING_IMPRESSION_RETENTION_DAYS)
        ).count(),
    }


@transaction.atomic
def erase_reading_history(user_id: int) -> ErasedReadingHistory:
    """Delete what ranking may read about one account, for a Recommendation reset.

    HOME_FEED impressions stay: they never influence ranking.
    """

    events, _ = ReadingEvent.objects.filter(user_id=user_id).delete()
    impressions, _ = FeedImpression.objects.filter(
        user_id=user_id, surface=FeedImpression.Surface.FOR_YOU_FEED
    ).delete()
    return ErasedReadingHistory(reading_events=events, for_you_impressions=impressions)
