"""Celery adapters for the Opinion Engine (docs/architecture/opinion-engine.md).

Refreshes have no Celery retry: a failure is recorded on DiscussionState and
the reconciliation sweep dispatches it again. Results carry outcomes and
counts only, because Celery logs them.
"""

import logging

from celery import shared_task
from django.conf import settings

from opinions.application.discussion_reconcile import reconciliation_candidates
from opinions.application.discussion_refresh import refresh_discussion as refresh_discussion_app
from opinions.application.discussion_state import TRIGGER_WRITE

logger = logging.getLogger("pulso.opinions.engine")

TRIGGER_SWEEP = "sweep"
# The first refresh of a large discussion embeds every Opinion on the CPU.
# Stored batches survive a timeout, so the next attempt continues from there.
REFRESH_SOFT_TIME_LIMIT_SECONDS = 180
REFRESH_TIME_LIMIT_SECONDS = 210


@shared_task(
    name="opinions.refresh_discussion",
    soft_time_limit=REFRESH_SOFT_TIME_LIMIT_SECONDS,
    time_limit=REFRESH_TIME_LIMIT_SECONDS,
)
def refresh_discussion(story_id: int, *, trigger: str = TRIGGER_WRITE) -> dict:
    """Rebuild one Story's Perspectives."""

    result = refresh_discussion_app(story_id, trigger=trigger)
    return {
        "outcome": str(result.outcome),
        "eligible": result.eligible_count,
        "embedded": result.embedded_count,
        "groups": result.group_count,
        "unassigned": result.unassigned_count,
    }


@shared_task(name="opinions.reconcile_discussions")
def reconcile_discussions() -> dict:
    """Dispatch a bounded batch of discussions that need a refresh and have none queued.

    A dispatch expires after one sweep interval, so sweeps do not pile up
    duplicate tasks while no worker is consuming.
    """

    story_ids = reconciliation_candidates()
    for story_id in story_ids:
        refresh_discussion.apply_async(
            args=(story_id,),
            kwargs={"trigger": TRIGGER_SWEEP},
            expires=settings.OPINIONS_DISCUSSION_RECONCILE_INTERVAL_SECONDS,
        )
    logger.info(
        "discussion_reconcile",
        extra={
            "operation": "discussion_reconcile",
            "outcome": "ok",
            "dispatched": len(story_ids),
            "limit": settings.OPINIONS_DISCUSSION_RECONCILE_BATCH,
        },
    )
    return {"dispatched": len(story_ids)}
