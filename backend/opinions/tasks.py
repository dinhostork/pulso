"""Celery adapters for the Opinion Engine (docs/architecture/opinion-engine.md)."""

import logging

from celery import shared_task

logger = logging.getLogger("pulso.opinions.engine")


@shared_task(name="opinions.refresh_discussion")
def refresh_discussion(story_id: int) -> None:
    """Rebuild one Story's Perspectives. A stub until #94 implements the refresh."""
    logger.info(
        "discussion_refresh",
        extra={"operation": "discussion_refresh", "outcome": "not_implemented"},
    )
