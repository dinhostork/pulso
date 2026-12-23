"""Operator refresh and reprocess of discussions (#97).

An operator's request is explicit, so it is not gated by
OPINIONS_DISCUSSION_REFRESH_ENABLED, which controls automatic dispatch only.
"""

import logging
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from django.db import transaction

from news.application.story_read import StoryNotFound, story_participation_state
from opinions.application.discussion_refresh import RefreshResult, refresh_discussion
from opinions.application.discussion_state import TRIGGER_OPERATOR, mark_discussion_stale
from opinions.application.embeddings import configured_provider
from opinions.models import DiscussionState, OpinionEmbedding

logger = logging.getLogger("pulso.opinions.engine")


class DiscussionUnavailable(Exception):
    """The Story is unknown, archived or has no members."""


class DispatchFailed(Exception):
    """The broker refused a refresh; earlier ones in the batch stay queued."""


@dataclass(frozen=True)
class RefreshTarget:
    story_id: int
    refresh_state: str | None  # None when the Story has no state row yet
    refresh_error: str = ""
    attempts: int = 0


@dataclass(frozen=True)
class ReprocessPlan:
    story_id: int
    model_key: str
    embedding_count: int


def log_operation(operation: str, outcome: str, count: int) -> None:
    logger.info(operation, extra={"operation": operation, "outcome": outcome, "count": count})


# Refresh ---------------------------------------------------------------------


def refresh_targets(story_ids: Iterable[int]) -> list[RefreshTarget]:
    """The recorded state of each Story, in the given order."""

    story_ids = list(story_ids)
    states = {
        row[0]: RefreshTarget(*row)
        for row in DiscussionState.objects.filter(story_id__in=story_ids).values_list(
            "story_id", "refresh_state", "refresh_error", "attempts"
        )
    }
    return [states.get(story_id, RefreshTarget(story_id, None)) for story_id in story_ids]


def preview_refresh(count: int) -> None:
    log_operation("discussion_operator_refresh", "dry_run", count)


def dispatch_refreshes(story_ids: Iterable[int]) -> Iterator[int]:
    """Queue one refresh per Story, yielding each ID once the broker has it."""

    from opinions.tasks import refresh_discussion as task

    count = 0
    outcome = "dispatched"
    try:
        for story_id in story_ids:
            try:
                task.apply_async(args=(story_id,), kwargs={"trigger": TRIGGER_OPERATOR})
            except Exception as exc:
                outcome = "dispatch_failed"
                raise DispatchFailed(type(exc).__name__) from None
            count += 1
            yield story_id
    finally:
        log_operation("discussion_operator_refresh", outcome, count)


def run_refreshes(story_ids: Iterable[int]) -> Iterator[tuple[int, RefreshResult]]:
    """Refresh each Story in this process; a failure does not stop the others."""

    count = 0
    try:
        for story_id in story_ids:
            result = refresh_discussion(story_id, trigger=TRIGGER_OPERATOR)
            count += 1
            yield story_id, result
    finally:
        log_operation("discussion_operator_refresh", "ran", count)


# Reprocess -------------------------------------------------------------------


def _embeddings(story_id: int, model_key: str):
    return OpinionEmbedding.objects.filter(opinion__story_id=story_id, model_key=model_key)


@transaction.atomic
def reprocess_discussion(story_id: int, *, apply: bool) -> ReprocessPlan:
    """Delete the configured model's vectors of a Story and mark it STALE.

    Without `apply`, only count them. The state row is locked first, as for
    every derived write: a refresh in flight then finds its vectors gone and
    gives way. Readers keep the current generation until the next refresh.
    """

    try:
        available = story_participation_state(story_id) == "AVAILABLE"
    except StoryNotFound:
        available = False
    if not available:
        raise DiscussionUnavailable()
    model_key = configured_provider().identity.model_key
    if apply:
        mark_discussion_stale(story_id, trigger=TRIGGER_OPERATOR)
        count, _ = _embeddings(story_id, model_key).delete()
    else:
        count = _embeddings(story_id, model_key).count()
    transaction.on_commit(
        lambda: log_operation("discussion_reprocess", "reprocessed" if apply else "dry_run", count)
    )
    return ReprocessPlan(story_id, model_key, count)
