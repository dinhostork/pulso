"""Celery adapters for Reading retention (docs/architecture/recommendation.md).

The notice promises 30 days, so Beat always schedules both tasks and no setting
turns them off. A run is bounded; what it leaves is deleted by the next one.
"""

from celery import shared_task

from reading.application import impressions, reading_events

PRUNE_BATCH_SIZE = 1000
PRUNE_MAX_BATCHES = 100


def _prune(cutoff, prune) -> dict:
    result = prune(
        cutoff=cutoff, batch_size=PRUNE_BATCH_SIZE, max_batches=PRUNE_MAX_BATCHES, apply=True
    )
    return {"eligible": result.eligible, "deleted": result.deleted}


@shared_task(name="reading.prune_feed_impressions")
def prune_feed_impressions() -> dict:
    return _prune(impressions.retention_cutoff(), impressions.prune_feed_impressions)


@shared_task(name="reading.prune_reading_events")
def prune_reading_events() -> dict:
    return _prune(reading_events.retention_cutoff(), reading_events.prune_reading_events)
