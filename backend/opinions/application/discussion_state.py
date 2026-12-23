"""Mark a Story's discussion STALE and purge derived rows of erased text (#90).

The DiscussionState row is the mutex for every derived write of its Story
(ADR-0016, docs/architecture/opinion-engine.md "Lock order"). Write paths take
it after the Opinion/Reply tier and before leaf rows. The upsert is
unconditional: a conditional "only when not already STALE" update takes no lock
on an already STALE row, and could miss a refresh about to commit CURRENT with
an input that no longer matches.
"""

import logging
from collections.abc import Iterable

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from opinions.models import DiscussionState, OpinionEmbedding, OpinionPerspective, RefreshState

logger = logging.getLogger("pulso.opinions.engine")

TRIGGER_WRITE = "write"
TRIGGER_OPERATOR = "operator"


class _RefreshDispatch:
    """The after-commit callback for one Story; its type marks it for deduplication."""

    __slots__ = ("story_id", "trigger")

    def __init__(self, story_id: int, trigger: str):
        self.story_id = story_id
        self.trigger = trigger

    def __call__(self) -> None:
        from opinions.tasks import refresh_discussion

        try:
            refresh_discussion.apply_async(
                args=(self.story_id,),
                kwargs={"trigger": self.trigger},
                countdown=settings.OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS,
            )
        except Exception as exc:  # A broker outage must never fail a committed write.
            # The row stays STALE; the reconciliation sweep (#94) re-dispatches it.
            logger.warning(
                "discussion_dispatch",
                extra={
                    "operation": "discussion_dispatch",
                    "outcome": "dispatch_failed",
                    "exception_class": type(exc).__name__,
                },
            )


def _dispatch_registered(story_id: int) -> bool:
    # Django drops the callbacks of a rolled-back savepoint from this list, so
    # a mark inside a savepoint that is later undone does not suppress the next.
    return any(
        isinstance(callback, _RefreshDispatch) and callback.story_id == story_id
        for _, callback, _ in connection.run_on_commit
    )


def schedule_refresh(story_id: int, *, trigger: str = TRIGGER_WRITE) -> None:
    """Queue one refresh per Story after the caller's transaction commits, if enabled."""
    if not settings.OPINIONS_DISCUSSION_REFRESH_ENABLED or _dispatch_registered(story_id):
        return
    transaction.on_commit(_RefreshDispatch(story_id, trigger), robust=True)


def _log(outcome: str, count: int) -> None:
    transaction.on_commit(
        lambda: logger.info(
            "discussion_mark",
            extra={"operation": "discussion_mark", "outcome": outcome, "count": count},
        )
    )


def _upsert_stale(story_id: int, trigger: str = TRIGGER_WRITE) -> None:
    if not connection.in_atomic_block:
        raise RuntimeError("Marking a discussion STALE requires a caller-owned transaction.")
    DiscussionState.objects.bulk_create(
        [
            DiscussionState(
                story_id=story_id,
                refresh_state=RefreshState.STALE,
                refresh_error="",
                updated_at=timezone.now(),
            )
        ],
        update_conflicts=True,
        unique_fields=["story"],
        update_fields=["refresh_state", "refresh_error", "updated_at"],
    )
    schedule_refresh(story_id, trigger=trigger)


def mark_discussion_stale(story_id: int, *, trigger: str = TRIGGER_WRITE) -> None:
    """Upsert the Story's state to STALE (locking its row) and dispatch once after commit."""
    _upsert_stale(story_id, trigger)
    _log("marked", 1)


def purge_derived(opinion_ids: Iterable[int], story_id: int) -> int:
    """Lock the state first, then delete the Opinions' embeddings and memberships.

    Under READ COMMITTED the DELETEs run after the row lock is granted, so they
    also see rows a concurrent refresh committed while this transaction waited.
    Returns the number of derived rows deleted.
    """
    opinion_ids = list(opinion_ids)
    _upsert_stale(story_id)
    memberships, _ = OpinionPerspective.objects.filter(opinion_id__in=opinion_ids).delete()
    embeddings, _ = OpinionEmbedding.objects.filter(opinion_id__in=opinion_ids).delete()
    _log("purged", memberships + embeddings)
    return memberships + embeddings
