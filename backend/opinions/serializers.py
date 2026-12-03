"""Shared Opinion projection for single reads and future lists."""

from datetime import UTC

from django.db.models import Count, Exists, IntegerField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce

from opinions.domain.lifecycle import ContentState
from opinions.models import ContentReport, Opinion, Reply, Representation


def utc_string(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value else None


def _count(queryset):
    return Coalesce(
        Subquery(
            queryset.order_by().values("opinion_id").annotate(total=Count("pk")).values("total")
        ),
        Value(0),
        output_field=IntegerField(),
    )


def opinion_projection(viewer_id):
    marks = Representation.objects.filter(opinion_id=OuterRef("pk"))
    return Opinion.objects.select_related("author").annotate(
        published_reply_count=_count(
            Reply.objects.filter(opinion_id=OuterRef("pk"), state=ContentState.PUBLISHED)
        ),
        mark_count=_count(marks),
        viewer_mark_revision=Subquery(
            marks.filter(user_id=viewer_id).values("opinion_revision")[:1]
        ),
        viewer_reported=Exists(
            ContentReport.objects.filter(opinion_id=OuterRef("pk"), reporter_id=viewer_id)
        ),
    )


def serialize_opinion(opinion, viewer_id):
    visible = opinion.state == ContentState.PUBLISHED
    revision = opinion.revision if visible else None
    mark_revision = opinion.viewer_mark_revision if visible else None
    return {
        "id": str(opinion.pk),
        "story_id": str(opinion.story_id),
        "state": opinion.state,
        "author": {"display_name": opinion.author.display_name} if visible else None,
        "position": opinion.position if visible else None,
        "body": opinion.body if visible else None,
        "created_at": utc_string(opinion.created_at),
        "edited_at": utc_string(opinion.edited_at),
        "revision": revision,
        "reply_count": opinion.published_reply_count,
        "represents_count": opinion.mark_count if visible else None,
        "viewer": {
            "is_author": visible and opinion.author_id == viewer_id,
            "represents_me": mark_revision is not None,
            "represents_me_outdated": mark_revision is not None and mark_revision != revision,
            "reported": visible and opinion.viewer_reported,
        },
    }
