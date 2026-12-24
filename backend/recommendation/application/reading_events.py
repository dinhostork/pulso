"""Accept reading events, only while the reader's preference allows it (#128)."""

import logging
import time

from django.db import transaction

from reading.application.reading_events import (
    EventBatchInvalid,
    EventOutcome,
    outcome_counts,
    store_reading_events,
    validate_reading_events,
)
from recommendation.application.preferences import PersonalizationRefused, lock_active_preference

logger = logging.getLogger("pulso.recommendation.reading_events")


def log_batch(outcome: str, started: float, **counts) -> None:
    """Outcome and counts only: never an account, Story, Article, event or session."""

    logger.info(
        "Reading event batch completed",
        extra={
            "operation": "reading_event_batch",
            "outcome": outcome,
            "duration_ms": round((time.monotonic() - started) * 1000),
            **(counts or {"count": 0}),
        },
    )


def accept_reading_events(*, user, data, started: float) -> tuple[EventOutcome, ...]:
    """Validate the whole batch, then store it under the preference lock."""

    try:
        events = validate_reading_events(data)
        with transaction.atomic():
            lock_active_preference(user.pk)
            outcomes = store_reading_events(user=user, events=events)
    except EventBatchInvalid:
        log_batch("invalid", started)
        raise
    except PersonalizationRefused as refusal:
        log_batch(refusal.code, started)
        raise
    log_batch("processed", started, **outcome_counts(outcomes))
    return outcomes
