"""Select the discussions whose refresh was lost, failed or never requested (#94)."""

from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from news.models import Story
from opinions.application.embeddings import configured_provider, generation_keys
from opinions.domain.lifecycle import ContentState
from opinions.models import DiscussionGeneration, DiscussionState, Opinion, RefreshState


def _idle(now):
    """STALE or FAILED states left alone for longer than their delay, oldest first."""

    stale = now - timedelta(seconds=settings.OPINIONS_DISCUSSION_RECONCILE_STALE_SECONDS)
    failed = now - timedelta(seconds=settings.OPINIONS_DISCUSSION_RECONCILE_FAILED_SECONDS)
    return DiscussionState.objects.filter(
        Q(refresh_state=RefreshState.STALE, updated_at__lt=stale)
        | Q(refresh_state=RefreshState.FAILED, updated_at__lt=failed),
        story__status=Story.Status.ACTIVE,
    ).order_by("updated_at", "pk")


def _never_marked():
    """Stories discussed before the write hooks (#90) existed: Opinions but no state row."""

    return Story.objects.filter(
        ~Exists(DiscussionState.objects.filter(story_id=OuterRef("pk"))),
        Exists(Opinion.objects.filter(story_id=OuterRef("pk"), state=ContentState.PUBLISHED)),
        status=Story.Status.ACTIVE,
    ).order_by("pk")


def _outdated():
    """CURRENT states whose generation was not built with the configured keys."""

    keys = generation_keys(configured_provider().identity)
    return DiscussionState.objects.filter(
        ~Exists(
            DiscussionGeneration.objects.filter(
                story_id=OuterRef("pk"),
                is_current=True,
                model_key=keys.model_key,
                clustering_key=keys.clustering_key,
                labeler_key=keys.labeler_key,
            )
        ),
        refresh_state=RefreshState.CURRENT,
        story__status=Story.Status.ACTIVE,
    ).order_by("pk")


def reconciliation_candidates() -> list[int]:
    """At most OPINIONS_DISCUSSION_RECONCILE_BATCH Story ids, lost work first."""

    limit = settings.OPINIONS_DISCUSSION_RECONCILE_BATCH
    story_ids: list[int] = []
    for select in (lambda: _idle(timezone.now()), _never_marked, _outdated):
        if (room := limit - len(story_ids)) <= 0:
            break
        story_ids.extend(select().values_list("pk", flat=True)[:room])
    return story_ids
