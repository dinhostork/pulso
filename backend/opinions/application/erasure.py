"""Erase authored content using the same transitions as author withdrawal."""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q

from accounts.models import User
from opinions.application.discussion_state import purge_derived
from opinions.application.participation import _erase_locked_opinion
from opinions.application.replies import _erase_locked_reply
from opinions.domain.lifecycle import ContentState
from opinions.models import ContentReport, Opinion, Position, Reply, Representation


@dataclass(frozen=True)
class ErasureSummary:
    opinions: int
    replies: int
    positions: int
    representations: int
    reports_filed: int


class DiscussionErasureError(RuntimeError):
    """Authored discussion state is inconsistent; nothing can be erased safely."""


def _live_authored(model, user):
    return model.objects.filter(
        author=user, state__in=(ContentState.PUBLISHED, ContentState.REMOVED)
    )


def _summary(user, *, opinions: int, replies: int, positions: int) -> ErasureSummary:
    return ErasureSummary(
        opinions=opinions,
        replies=replies,
        positions=positions,
        representations=Representation.objects.filter(
            Q(user=user) | Q(opinion__in=_live_authored(Opinion, user))
        ).count(),
        reports_filed=ContentReport.objects.filter(reporter=user).count(),
    )


def preview_discussion_erasure(user: User) -> ErasureSummary:
    return _summary(
        user,
        opinions=_live_authored(Opinion, user).count(),
        replies=_live_authored(Reply, user).count(),
        positions=Position.objects.filter(user=user).count(),
    )


def erase_discussion_participation(user: User) -> ErasureSummary:
    """Withdraw live content in the caller's transaction, after its account lock."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Discussion erasure requires a caller-owned transaction.")

    # Materialize each lock tier before proceeding to the next one. In
    # particular, do not resolve reports until both content tiers are locked.
    positions = {
        position.story_id: position
        for position in Position.objects.select_for_update().filter(user=user).order_by("pk")
    }
    # NO KEY UPDATE keeps a refresh's foreign-key checks on the Opinion compatible (#90).
    opinions = list(_live_authored(Opinion, user).select_for_update(no_key=True).order_by("pk"))
    replies = list(_live_authored(Reply, user).select_for_update().order_by("pk"))
    summary = _summary(user, opinions=len(opinions), replies=len(replies), positions=len(positions))
    # DiscussionState tier: Stories in ascending ID order keep one global lock
    # order; derived rows go before any leaf write (reports, marks, events).
    by_story: dict[int, list[int]] = {}
    for opinion in opinions:
        by_story.setdefault(opinion.story_id, []).append(opinion.pk)
    for story_id in sorted(by_story):
        purge_derived(by_story[story_id], story_id)
    for opinion in opinions:
        position = positions.get(opinion.story_id)
        if position is None:
            raise DiscussionErasureError("A live Opinion requires a Position.")
        _erase_locked_opinion(opinion, position)
    for reply in replies:
        _erase_locked_reply(reply)
    return summary
