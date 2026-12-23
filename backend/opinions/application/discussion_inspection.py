"""Explain one Story's discussion from recorded state (#97); never groups anything.

Counts are live, as readers see them (`perspective_read`). Content is loaded
only when asked for and never carries an author.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from django.conf import settings
from django.db.models import Count

from news.models import Story
from opinions.application.discussion_operations import log_operation
from opinions.application.discussion_read import _discussion_snapshot
from opinions.application.embeddings import configured_provider, generation_keys
from opinions.application.perspective_read import eligible_counts, eligible_memberships
from opinions.domain.generations import GenerationKeys, input_signature
from opinions.domain.lifecycle import ContentState
from opinions.domain.pulse import PULSE_ORDER
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
)
from semantic.providers import UnknownEmbeddingProvider


@dataclass(frozen=True)
class MemberContent:
    opinion_id: int
    similarity: float
    representative_rank: int | None
    body: str


@dataclass(frozen=True)
class PerspectiveSummary:
    lineage_id: int
    position: str
    eligible_members: int
    built_members: int
    visible: bool
    counterpoint_id: int | None  # the target's lineage
    label_terms: tuple[str, ...] | None  # None unless content was asked for
    members: tuple[MemberContent, ...]


@dataclass(frozen=True)
class PositionSummary:
    position: str
    eligible: int
    perspectives: int  # visible ones
    unassigned: int  # in no visible Perspective, as in the Pulse


@dataclass(frozen=True)
class GenerationSummary:
    generation_id: int
    generated_at: datetime
    input_signature: str
    keys: GenerationKeys
    configured: bool | None  # None when the provider setting is invalid
    matches_opinions: bool  # built from the Opinions eligible now
    retired_lineage_ids: tuple[int, ...]


@dataclass(frozen=True)
class DiscussionExplanation:
    story_id: int
    story_status: str
    state: DiscussionState | None
    generation: GenerationSummary | None
    superseded_generations: int
    positions: tuple[PositionSummary, ...]
    perspectives: tuple[PerspectiveSummary, ...]


def _configured(keys: GenerationKeys) -> bool | None:
    try:
        return generation_keys(configured_provider().identity) == keys
    except UnknownEmbeddingProvider:
        return None


def _generation(story_id: int) -> GenerationSummary | None:
    row = DiscussionGeneration.objects.filter(story_id=story_id, is_current=True).first()
    if row is None:
        return None
    keys = GenerationKeys(row.model_key, row.clustering_key, row.labeler_key)
    eligible = Opinion.objects.filter(story_id=story_id, state=ContentState.PUBLISHED)
    committed = input_signature(eligible.values_list("pk", "revision", "position"), keys)
    # The refresh stamps a generation and the lineages it retires with one instant.
    retired = PerspectiveLineage.objects.filter(story_id=story_id, retired_at=row.generated_at)
    return GenerationSummary(
        generation_id=row.pk,
        generated_at=row.generated_at,
        input_signature=row.input_signature,
        keys=keys,
        configured=_configured(keys),
        matches_opinions=committed == row.input_signature,
        retired_lineage_ids=tuple(retired.order_by("pk").values_list("pk", flat=True)),
    )


def _members(perspective_id: int, limit: int) -> tuple[MemberContent, ...]:
    rows = (
        eligible_memberships()
        .filter(perspective_id=perspective_id)
        .order_by("-similarity", "opinion_id")
        .values_list("opinion_id", "similarity", "representative_rank", "opinion__body")[:limit]
    )
    return tuple(MemberContent(*row) for row in rows)


def _perspectives(
    generation_id: int, *, show_content: bool, member_limit: int
) -> tuple[PerspectiveSummary, ...]:
    live = dict(
        eligible_memberships()
        .filter(generation_id=generation_id)
        .order_by()
        .values("perspective_id")
        .annotate(count=Count("pk"))
        .values_list("perspective_id", "count")
    )
    counterpoints = dict(
        PerspectiveRelation.objects.filter(source__generation_id=generation_id).values_list(
            "source_id", "target__lineage_id"
        )
    )
    summaries = [
        PerspectiveSummary(
            lineage_id=row.lineage_id,
            position=row.position,
            eligible_members=live.get(row.pk, 0),
            built_members=row.member_count,
            visible=live.get(row.pk, 0) >= settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS,
            counterpoint_id=counterpoints.get(row.pk),
            label_terms=tuple(row.label_terms) if show_content else None,
            members=_members(row.pk, member_limit) if show_content else (),
        )
        for row in Perspective.objects.filter(generation_id=generation_id)
    ]
    order = {position.value: index for index, position in enumerate(PULSE_ORDER)}
    return tuple(
        sorted(summaries, key=lambda p: (order[p.position], -p.eligible_members, p.lineage_id))
    )


def explain_discussion(
    story_id: int, *, show_content: bool = False, member_limit: int = 10
) -> DiscussionExplanation:
    """Everything recorded about a Story's discussion, read in one READ ONLY snapshot."""

    with _discussion_snapshot():
        status = Story.objects.values_list("status", flat=True).get(pk=story_id)
        state = DiscussionState.objects.filter(story_id=story_id).first()
        generation = _generation(story_id)
        superseded = DiscussionGeneration.objects.filter(
            story_id=story_id, is_current=False
        ).count()
        perspectives = (
            _perspectives(
                generation.generation_id, show_content=show_content, member_limit=member_limit
            )
            if generation
            else ()
        )
        eligible = dict(eligible_counts(story_id))
    visible, assigned = Counter(), Counter()
    for perspective in perspectives:
        if perspective.visible:
            visible[perspective.position] += 1
            assigned[perspective.position] += perspective.eligible_members
    positions = tuple(
        PositionSummary(
            position=position.value,
            eligible=eligible.get(position, 0),
            perspectives=visible[position],
            unassigned=eligible.get(position, 0) - assigned[position],
        )
        for position in PULSE_ORDER
    )
    log_operation("discussion_explain", "ok", len(perspectives))
    return DiscussionExplanation(
        story_id, status, state, generation, superseded, positions, perspectives
    )
