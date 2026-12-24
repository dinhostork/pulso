"""Bounded, idempotent FeedImpression acceptance and retention (ADR-0011, ADR-0012).

An impression is a client-reported qualified exposure of a Story card, on
HOME_FEED (Latest) or FOR_YOU_FEED. Validation proves only the report's shape
and bounds: it does not prove the Story was served or seen, and forged reports
remain possible.
"""

import logging
import time
from datetime import datetime

from django.conf import settings
from django.utils import timezone

from news.models import Story
from reading.application.event_batches import (
    EventBatchInvalid,
    EventOutcome,
    EventReader,
    PruneResult,
    ReportedEvent,
    cutoff_before,
    outcome_counts,
    prune_received_before,
    store_events,
    strict_int,
    validate_batch,
)
from reading.models import MAX_IMPRESSION_POSITION, FeedImpression

EVENT_FIELDS = frozenset(
    {
        "event_id",
        "story_id",
        "feed_session_id",
        "position",
        "surface",
        "policy_version",
        "occurred_at",
    }
)
EVENT_UNIQUE = "reading_impression_user_event_unique"
EXPOSURE_UNIQUE = "reading_impression_exposure_unique"
logger = logging.getLogger("pulso.reading.impressions")


def _now() -> datetime:
    """The server clock; tests replace this function instead of sleeping."""

    return timezone.now()


def _read_event(reader: EventReader, value: dict) -> ReportedEvent:
    position = strict_int(value["position"])
    if position is None or not 0 <= position <= MAX_IMPRESSION_POSITION:
        reader.fail("position", f"Must be an integer between 0 and {MAX_IMPRESSION_POSITION}.")
    surfaces = FeedImpression.Surface.values
    if value["surface"] not in surfaces:
        reader.fail("surface", f"Must be {' or '.join(surfaces)}.")
    story_id = reader.product_id("story_id")
    return ReportedEvent(
        wire_event_id=value["event_id"],
        event_id=reader.uuid("event_id"),
        reported={
            "original_story_id": story_id,
            "feed_session_id": reader.uuid("feed_session_id"),
            "position": position,
            "surface": value["surface"],
            "policy_version": reader.policy_version(),
            "occurred_at": reader.occurred_at(),
        },
        # Nulled when the Story is deleted, so a replay compares the original ID.
        derived={"story_id": story_id},
    )


def _log_batch(outcome: str, started: float, **counts) -> None:
    logger.info(
        "Feed impression batch completed",
        extra={
            "operation": "feed_impression_batch",
            "outcome": outcome,
            "duration_ms": round((time.monotonic() - started) * 1000),
            **counts,
        },
    )


def log_rejected_request(reason: str, started: float) -> None:
    """Record a transport-level rejection (size, media type, JSON) by reason only."""

    _log_batch("invalid", started, rejection_reason=reason, count=0)


def accept_feed_impressions(*, user, data, started: float) -> tuple[EventOutcome, ...]:
    """Validate a parsed request body, then persist each new exposure once.

    `user` and `received_at` are server-derived. Outcomes follow input order and
    never mutate an already accepted row.
    """

    now = _now()
    try:
        events = validate_batch(data, now=now, fields=EVENT_FIELDS, read=_read_event)
    except EventBatchInvalid:
        _log_batch("invalid", started, rejection_reason="structure", count=0)
        raise

    known = set(
        Story.objects.filter(pk__in={event.derived["story_id"] for event in events}).values_list(
            "pk", flat=True
        )
    )
    outcomes = store_events(
        FeedImpression,
        user=user,
        events=events,
        received_at=now,
        unique_constraints={EVENT_UNIQUE, EXPOSURE_UNIQUE},
        missing=lambda event: None if event.derived["story_id"] in known else "story_not_found",
    )
    _log_batch("processed", started, **outcome_counts(outcomes))
    return outcomes


def retention_cutoff(*, days: int | None = None) -> datetime:
    """The receipt time before which rows are past retention."""

    return cutoff_before(
        _now(), settings.READING_IMPRESSION_RETENTION_DAYS if days is None else days
    )


def prune_feed_impressions(
    *, cutoff: datetime, batch_size: int, max_batches: int | None = None, apply: bool = False
) -> PruneResult:
    """Count, and with `apply` delete, impressions received before one fixed cutoff."""

    return prune_received_before(
        FeedImpression,
        cutoff=cutoff,
        batch_size=batch_size,
        max_batches=max_batches,
        apply=apply,
        logger=logger,
        message="Feed impression retention completed",
        operation="feed_impression_prune",
    )
