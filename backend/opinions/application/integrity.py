"""Read-only consistency checks of participation (Phase 4) and derived rows (#97).

Every check counts rows and returns no identifier or content. Errors mean a
broken invariant; the informational counts describe states that can be normal.
"""

import logging
from itertools import groupby
from operator import itemgetter

from django.db.models import Count, Exists, F, OuterRef, Q

from news.models import Story
from opinions.domain.generations import GenerationKeys, input_signature
from opinions.domain.lifecycle import ContentState, PositionState, PositionValue
from opinions.models import (
    ContentReport,
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveRelation,
    Position,
    RefreshState,
    ReportState,
)

logger = logging.getLogger("pulso.opinions.engine")


def participation_errors() -> dict[str, int]:
    authored = Opinion.objects.filter(story_id=OuterRef("story_id"), author_id=OuterRef("user_id"))
    position = Position.objects.filter(
        story_id=OuterRef("story_id"),
        user_id=OuterRef("author_id"),
        value=OuterRef("position"),
    )
    return {
        "active_without_published": Position.objects.filter(state=PositionState.ACTIVE)
        .filter(~Exists(authored.filter(state=ContentState.PUBLISHED)))
        .count(),
        "published_without_matching_active": Opinion.objects.filter(state=ContentState.PUBLISHED)
        .filter(~Exists(position.filter(state=PositionState.ACTIVE)))
        .count(),
        "suspended_without_removed": Position.objects.filter(state=PositionState.SUSPENDED)
        .filter(~Exists(authored.filter(state=ContentState.REMOVED)))
        .count(),
        "removed_without_matching_suspended": Opinion.objects.filter(state=ContentState.REMOVED)
        .filter(~Exists(position.filter(state=PositionState.SUSPENDED)))
        .count(),
        "open_report_empty_snapshot": ContentReport.objects.filter(
            state=ReportState.OPEN, body_snapshot=""
        ).count(),
        "resolved_report_with_snapshot": ContentReport.objects.filter(state=ReportState.RESOLVED)
        .exclude(body_snapshot="")
        .count(),
    }


def engine_errors() -> dict[str, int]:
    """Derived rows that outlived erased text, or that no refresh could have written."""

    undecided = PositionValue.UNDECIDED
    return {
        "membership_of_deleted_opinion": OpinionPerspective.objects.filter(
            opinion__state=ContentState.DELETED
        ).count(),
        "embedding_of_erased_opinion": OpinionEmbedding.objects.filter(
            Q(opinion__state=ContentState.DELETED) | Q(opinion__author__isnull=True)
        ).count(),
        "story_with_several_current_generations": DiscussionGeneration.objects.filter(
            is_current=True
        )
        .order_by()
        .values("story_id")
        .annotate(current=Count("pk"))
        .filter(current__gt=1)
        .count(),
        "perspective_position_mismatch": Perspective.objects.exclude(
            position=F("lineage__position")
        ).count(),
        "relation_between_invalid_positions": PerspectiveRelation.objects.filter(
            Q(source__position=F("target__position"))
            | Q(source__position=undecided)
            | Q(target__position=undecided)
        ).count(),
    }


def drifted_discussions() -> int:
    """CURRENT discussions whose signature is not that of their committed eligible set.

    Signatures are computed with the keys recorded on the generation, so a
    changed setting is not drift. A write that commits while this runs may be
    counted, which is why the number is informational.
    """

    current = DiscussionState.objects.filter(refresh_state=RefreshState.CURRENT)
    stored = dict(current.values_list("story_id", "input_signature"))
    keys = {
        story_id: GenerationKeys(*recorded)
        for story_id, *recorded in DiscussionGeneration.objects.filter(
            is_current=True, story_id__in=current.values("story_id")
        ).values_list("story_id", "model_key", "clustering_key", "labeler_key")
    }
    eligible = (
        Opinion.objects.filter(
            state=ContentState.PUBLISHED, story_id__in=current.values("story_id")
        )
        .order_by("story_id")
        .values_list("story_id", "pk", "revision", "position")
    )
    matching, seen = 0, set()
    for story_id, rows in groupby(eligible.iterator(), key=itemgetter(0)):
        seen.add(story_id)
        if story_id in keys and story_id in stored:
            signature = input_signature((row[1:] for row in rows), keys[story_id])
            matching += signature == stored[story_id]
    matching += sum(
        story_id in keys and input_signature((), keys[story_id]) == signature
        for story_id, signature in stored.items()
        if story_id not in seen
    )
    return len(stored) - matching


def informational_counts() -> dict[str, int]:
    return {
        "archived_with_participation": Story.objects.filter(
            Q(Exists(Position.objects.filter(story_id=OuterRef("pk"))))
            | Q(Exists(Opinion.objects.filter(story_id=OuterRef("pk")))),
            status=Story.Status.ARCHIVED,
        ).count(),
        "current_with_signature_drift": drifted_discussions(),
    }


def audit() -> tuple[dict[str, int], dict[str, int]]:
    """Every error count and every informational count, in a stable order."""

    errors = {**participation_errors(), **engine_errors()}
    information = informational_counts()
    failed = sum(errors.values())
    logger.log(
        logging.WARNING if failed else logging.INFO,
        "discussion_integrity",
        extra={
            "operation": "discussion_integrity",
            "outcome": "failed" if failed else "ok",
            "count": failed,
        },
    )
    return errors, information
