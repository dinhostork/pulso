"""Read the current generation's Perspectives, counting live (#98).

Every count, list and link here uses eligible memberships: the Opinion is
`PUBLISHED` and still at the revision that was grouped. A removal, deletion or
edit therefore shows at once, before any refresh, and a Perspective left with
fewer than `OPINIONS_PERSPECTIVE_MIN_MEMBERS` eligible members is not visible
anywhere: not in the Pulse, not by ID and not as a counterpoint.

Marks, replies and recency are never read to choose or order anything
(ADR-0015). Callers of the helpers own the REPEATABLE READ transaction. See
docs/architecture/opinion-engine.md, "API and DTOs".
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from django.conf import settings
from django.db.models import Count, F, Q

from news.application.story_cursors import CursorError, decode_cursor, encode_cursor
from opinions.application.discussion_read import (
    PRIVATE_AUTHOR_FIELDS,
    DiscussionPage,
    _discussion_snapshot,
    _require_available,
    _serialize_opinions,
)
from opinions.domain.lifecycle import ContentState, PositionValue
from opinions.domain.pulse import PULSE_ORDER
from opinions.domain.representatives import MAX_REPRESENTATIVES
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
    RefreshState,
    RelationKind,
)
from opinions.serializers import utc_string

MEMBER_SCOPE = "opinions.perspective.similarity-desc.v1"
MEMBER_ORDER = "perspective_similarity_desc_v1"
LABEL_KIND = "SYSTEM_KEY_TERMS"
MAX_COUNTERPOINT_OF = 3


class PerspectiveError(Exception):
    """A refused Perspective read, carrying its product error code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class VisiblePerspective:
    pk: int
    lineage_id: int
    position: PositionValue
    label_terms: list[str]
    member_count: int


@dataclass(frozen=True)
class CurrentDiscussion:
    """The Story's current generation as a reader may see it."""

    refresh_state: str | None
    generation_id: int | None
    generated_at: datetime | None
    visible: Mapping[int, VisiblePerspective] = field(default_factory=dict)  # by row ID
    # Source row ID -> target row ID; both ends are visible.
    counterpoints: Mapping[int, int] = field(default_factory=dict)


# Rows ------------------------------------------------------------------------


def eligible_memberships():
    return OpinionPerspective.objects.filter(
        opinion__state=ContentState.PUBLISHED, opinion_revision=F("opinion__revision")
    )


def visible_perspectives(generation_id: int):
    """`VisiblePerspective` fields of a generation, with live member counts."""

    return (
        Perspective.objects.filter(generation_id=generation_id)
        .annotate(
            eligible=Count(
                "memberships",
                filter=Q(
                    memberships__opinion__state=ContentState.PUBLISHED,
                    memberships__opinion_revision=F("memberships__opinion__revision"),
                ),
            )
        )
        .filter(eligible__gte=settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS)
        .values_list("pk", "lineage_id", "position", "label_terms", "eligible")
    )


def eligible_counts(story_id: int):
    """`(position, count)` of the Story's eligible Opinions, from the partial index."""

    return (
        Opinion.objects.filter(story_id=story_id, state=ContentState.PUBLISHED)
        .order_by()
        .values("position")
        .annotate(count=Count("*"))
        .values_list("position", "count")
    )


def _with_opinions(memberships):
    return memberships.select_related("opinion__author").defer(
        *(f"opinion__author__{name}" for name in PRIVATE_AUTHOR_FIELDS)
    )


def member_rows(perspective_pk: int):
    return _with_opinions(eligible_memberships().filter(perspective_id=perspective_pk)).order_by(
        "-similarity", "opinion_id"
    )


def _current_generation(story_id: int) -> tuple[int, datetime] | tuple[None, None]:
    row = (
        DiscussionGeneration.objects.filter(story_id=story_id, is_current=True)
        .values_list("pk", "generated_at")
        .first()
    )
    return row or (None, None)


def _current_discussion(story_id: int) -> CurrentDiscussion:
    refresh_state = (
        DiscussionState.objects.filter(story_id=story_id)
        .values_list("refresh_state", flat=True)
        .first()
    )
    generation_id, generated_at = _current_generation(story_id)
    if generation_id is None:
        return CurrentDiscussion(refresh_state, None, None)
    visible = {row[0]: VisiblePerspective(*row) for row in visible_perspectives(generation_id)}
    counterpoints = {
        source: target
        for source, target in PerspectiveRelation.objects.filter(
            source_id__in=list(visible), kind=RelationKind.COUNTERPOINT
        ).values_list("source_id", "target_id")
        if target in visible
    }
    return CurrentDiscussion(refresh_state, generation_id, generated_at, visible, counterpoints)


# Projections -----------------------------------------------------------------


def _state(discussion: CurrentDiscussion, *, has_eligible: bool) -> str:
    """`UPDATING` while a refresh is due, or when Opinions were never grouped."""

    due = discussion.refresh_state in (RefreshState.STALE, RefreshState.FAILED)
    ungrouped = discussion.generation_id is None and has_eligible
    return "UPDATING" if due or ungrouped else "CURRENT"


def _by_size(perspectives: Iterable[VisiblePerspective]) -> list[VisiblePerspective]:
    return sorted(perspectives, key=lambda item: (-item.member_count, item.lineage_id))


def _identity(perspective: VisiblePerspective) -> dict:
    return {
        "id": str(perspective.lineage_id),
        "position": perspective.position,
        "label_terms": perspective.label_terms,
        "label_kind": LABEL_KIND,
        "member_count": perspective.member_count,
    }


def _reference(perspective: VisiblePerspective, discussion: CurrentDiscussion) -> dict:
    return {
        **_identity(perspective),
        "has_counterpoint": perspective.pk in discussion.counterpoints,
    }


def _representatives(perspective_pks: list[int], viewer_id: int) -> dict[int, list[dict]]:
    """Eligible representatives of each Perspective, in stored rank order.

    A representative that is no longer eligible is left out, not replaced: the
    next refresh ranks again.
    """

    found: dict[int, list[dict]] = {pk: [] for pk in perspective_pks}
    if not perspective_pks:
        return found
    rows = list(
        _with_opinions(
            eligible_memberships().filter(
                perspective_id__in=perspective_pks, representative_rank__isnull=False
            )
        ).order_by("perspective_id", "representative_rank")
    )
    opinions = _serialize_opinions([row.opinion for row in rows], viewer_id)
    for row, opinion in zip(rows, opinions, strict=True):
        found[row.perspective_id].append(opinion)
    return found


def _viewer_perspective(discussion: CurrentDiscussion, viewer_id: int) -> VisiblePerspective | None:
    """The visible Perspective holding the viewer's own eligible Opinion."""

    if discussion.generation_id is None:
        return None
    pk = (
        eligible_memberships()
        .filter(generation_id=discussion.generation_id, opinion__author_id=viewer_id)
        .values_list("perspective_id", flat=True)
        .first()
    )
    return discussion.visible.get(pk)


# Reads -----------------------------------------------------------------------


def pulse_perspectives(*, story_id: int, viewer_id: int) -> tuple[dict, str | None]:
    """The Pulse's `perspectives` member and the viewer's Perspective ID.

    `unassigned_count` counts Opinions in no visible Perspective, so members
    of a Perspective beyond the listed ones (`more_count`) are not in it.
    """

    discussion = _current_discussion(story_id)
    eligible = dict(eligible_counts(story_id))
    limit = settings.OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION
    groups = {
        position: _by_size(p for p in discussion.visible.values() if p.position == position)
        for position in PULSE_ORDER
    }
    listed = [item for group in groups.values() for item in group[:limit]]
    representatives = _representatives([item.pk for item in listed], viewer_id)
    own = _viewer_perspective(discussion, viewer_id)
    by_position = [
        {
            "position": position.value,
            "items": [
                {
                    **_reference(item, discussion),
                    "representative": next(iter(representatives[item.pk]), None),
                }
                for item in group[:limit]
            ],
            "more_count": max(0, len(group) - limit),
            "unassigned_count": eligible.get(position, 0) - sum(p.member_count for p in group),
        }
        for position, group in groups.items()
    ]
    perspectives = {
        "state": _state(discussion, has_eligible=bool(eligible)),
        "generated_at": utc_string(discussion.generated_at),
        "by_position": by_position,
    }
    return perspectives, str(own.lineage_id) if own else None


def _story_of(lineage_id: int) -> int:
    story_id = (
        PerspectiveLineage.objects.filter(pk=lineage_id).values_list("story_id", flat=True).first()
    )
    if story_id is None:
        raise PerspectiveError("perspective_not_found")
    _require_available(story_id)
    return story_id


def perspective_for_viewer(*, perspective_id: int, viewer_id: int) -> dict:
    """One Perspective by its public (lineage) ID.

    Raises `PerspectiveError` when it never existed or is no longer visible,
    and `StoryUnavailable` when its Story is archived.
    """

    with _discussion_snapshot():
        story_id = _story_of(perspective_id)
        discussion = _current_discussion(story_id)
        own = next((p for p in discussion.visible.values() if p.lineage_id == perspective_id), None)
        if own is None:
            raise PerspectiveError("perspective_changed")
        representatives = _representatives([own.pk], viewer_id)[own.pk]
        viewer_perspective = _viewer_perspective(discussion, viewer_id)
    target = discussion.counterpoints.get(own.pk)
    # A mutual link would name the same Perspective twice; it is the counterpoint.
    incoming = _by_size(
        discussion.visible[source]
        for source, end in discussion.counterpoints.items()
        if end == own.pk and source != target
    )
    return {
        **_identity(own),
        "story_id": str(story_id),
        "representatives": representatives[:MAX_REPRESENTATIVES],
        "counterpoint": (
            None if target is None else _reference(discussion.visible[target], discussion)
        ),
        "counterpoint_of": [
            _reference(item, discussion) for item in incoming[:MAX_COUNTERPOINT_OF]
        ],
        "state": _state(discussion, has_eligible=True),
        "generated_at": utc_string(discussion.generated_at),
        "viewer": {"is_member": viewer_perspective == own},
    }


def _decode_member_cursor(token: str, context: str, limit: int) -> tuple[int, float, int]:
    """The generation, similarity and Opinion ID a member cursor continues from."""

    cursor = decode_cursor(token, expected_scope=MEMBER_SCOPE, page_size=limit)
    if cursor.context != context:
        raise CursorError()
    try:
        generation_id = int(cursor.watermark[1])
        similarity, opinion_id = float(cursor.last[0]), int(cursor.last[1])
    except ValueError:
        raise CursorError() from None
    if not math.isfinite(similarity):
        raise CursorError()
    return generation_id, similarity, opinion_id


def list_perspective_opinions(
    *, perspective_id: int, viewer_id: int, cursor: str | None = None, limit: int = 20
) -> DiscussionPage:
    """Eligible members, most similar to the group first; ties by Opinion ID.

    A cursor belongs to one generation: once another is current, it raises
    `generation_changed` and the reader starts again.
    """

    context = f"perspective:{perspective_id}"
    after = None if cursor is None else _decode_member_cursor(cursor, context, limit)
    with _discussion_snapshot():
        generation_id, _ = _current_generation(_story_of(perspective_id))
        row = visible_perspectives(generation_id).filter(lineage_id=perspective_id).first()
        if row is None:
            raise PerspectiveError("perspective_changed")
        query = member_rows(row[0])
        if after is not None:
            cursor_generation, similarity, opinion_id = after
            if cursor_generation != generation_id:
                raise PerspectiveError("generation_changed")
            query = query.filter(
                Q(similarity__lt=similarity) | Q(similarity=similarity, opinion_id__gt=opinion_id)
            )
        rows = list(query[: limit + 1])
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = encode_cursor(
                scope=MEMBER_SCOPE,
                context=context,
                page_size=limit,
                watermark=("generation", str(generation_id)),
                last=(repr(last.similarity), str(last.opinion_id)),
            )
        return DiscussionPage(
            _serialize_opinions([row.opinion for row in rows[:limit]], viewer_id),
            next_cursor,
            MEMBER_ORDER,
        )
