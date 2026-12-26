"""The reader's "Not interested" choices (#131)."""

from datetime import datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from news.application.story_read import story_participation_state
from recommendation.application.preferences import lock_preference
from recommendation.models import StoryDismissal


def dismissal_cutoff() -> datetime:
    """Dismissals made before this time no longer count, even while still stored."""

    return timezone.now() - timedelta(days=settings.RECOMMENDATION_DISMISSAL_RETENTION_DAYS)


def dismissed_story_ids(user_id: int) -> tuple[int, ...]:
    """The Stories the account does not want to see now, latest choice first."""

    rows = StoryDismissal.objects.filter(user_id=user_id, created_at__gte=dismissal_cutoff())
    return tuple(rows.order_by("-created_at", "-pk").values_list("story_id", flat=True))


@transaction.atomic
def dismiss_story(*, user_id: int, story_id: int) -> datetime:
    """Record the choice and return its time. Repeating it keeps the first time.

    An expired row that was not deleted yet starts again; otherwise the new
    choice would have no effect. Raises `StoryNotFound` for an unknown Story and
    accepts an archived one.
    """

    story_participation_state(story_id)
    lock_preference(user_id)
    dismissal, created = StoryDismissal.objects.get_or_create(user_id=user_id, story_id=story_id)
    if not created and dismissal.created_at < dismissal_cutoff():
        dismissal.created_at = timezone.now()
        dismissal.save(update_fields=["created_at"])
    return dismissal.created_at


def undo_dismissal(*, user_id: int, story_id: int) -> None:
    """Remove only this account's choice; absence is also success."""

    StoryDismissal.objects.filter(user_id=user_id, story_id=story_id).delete()
