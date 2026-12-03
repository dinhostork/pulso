"""Viewer-independent discussion pages with bounded, batched viewer decoration."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from django.db import connection, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from news.application.story_cursors import CursorError, decode_cursor, encode_cursor
from news.application.story_read import StoryUnavailable, story_participation_state
from opinions.application.participation import ParticipationError
from opinions.domain.lifecycle import ContentState, PositionValue
from opinions.models import ContentReport, Opinion, Reply, Representation
from opinions.serializers import serialize_opinion, serialize_reply, utc_string

OPINION_SCOPE = "opinions.story.created-desc.v1"
REPLY_SCOPE = "opinions.replies.created-asc.v1"
OPINION_ORDER = "opinion_created_desc_v1"
REPLY_ORDER = "reply_created_asc_v1"
_MAX_PK = 2**63 - 1


@dataclass(frozen=True)
class DiscussionPage:
    results: list[dict]
    next_cursor: str | None
    ordering: str


type SortKey = tuple[datetime, int]


@contextmanager
def _discussion_snapshot():
    if connection.in_atomic_block:
        raise RuntimeError("Discussion reads require their own transaction")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        yield


def _decode_key(pair: tuple[str, str]) -> SortKey:
    try:
        dt = parse_datetime(pair[0])
        raw_pk = pair[1]
        if (
            dt is None
            or timezone.is_naive(dt)
            or len(raw_pk) > 19
            or not raw_pk.isascii()
            or not raw_pk.isdecimal()
            or raw_pk.startswith("0")
            or not 0 < (pk := int(raw_pk)) <= _MAX_PK
        ):
            raise ValueError
    except ValueError, OverflowError:
        raise CursorError() from None
    return dt, pk


def _encode_key(key: SortKey) -> tuple[str, str]:
    dt, pk = key
    return utc_string(dt), str(pk)


def _cursor(token, scope, context, limit):
    if not 1 <= limit <= 50:
        raise ValueError("Discussion page size must be between 1 and 50")
    if token is None:
        return None, None
    decoded = decode_cursor(token, expected_scope=scope, page_size=limit)
    if decoded.context != context:
        raise CursorError()
    watermark, last = _decode_key(decoded.watermark), _decode_key(decoded.last)
    if last > watermark:
        raise CursorError()
    return watermark, last


def _at_most(key: SortKey) -> Q:
    time, pk = key
    return Q(created_at__lt=time) | Q(created_at=time, pk__lte=pk)


def _past(key: SortKey, *, newest_first: bool) -> Q:
    time, pk = key
    op = "lt" if newest_first else "gt"
    return Q(**{f"created_at__{op}": time}) | Q(created_at=time, **{f"pk__{op}": pk})


def _page_token(rows, *, scope, context, watermark, limit):
    last = rows[limit - 1]
    return encode_cursor(
        scope=scope,
        context=context,
        page_size=limit,
        watermark=_encode_key(watermark),
        last=_encode_key((last.created_at, last.pk)),
    )


def opinion_rows(story_id, position: PositionValue | None):
    query = Opinion.objects.filter(story_id=story_id)
    if position is None:
        visible_reply = Reply.objects.filter(
            opinion_id=OuterRef("pk"), state=ContentState.PUBLISHED
        )
        query = query.filter(Q(state=ContentState.PUBLISHED) | Q(Exists(visible_reply)))
    else:
        query = query.filter(state=ContentState.PUBLISHED, position=position)
    return (
        query.select_related("author")
        .defer(
            "author__password",
            "author__username",
            "author__email",
            "author__first_name",
            "author__last_name",
        )
        .order_by("-created_at", "-pk")
    )


def reply_rows(opinion_id):
    return Reply.objects.filter(opinion_id=opinion_id, state=ContentState.PUBLISHED)


def reply_counts(opinion_ids):
    return (
        Reply.objects.filter(opinion_id__in=opinion_ids, state=ContentState.PUBLISHED)
        .order_by()
        .values("opinion_id")
        .annotate(total=Count("opinion_id"))
        .values_list("opinion_id", "total")
    )


def mark_counts(opinion_ids):
    return (
        Representation.objects.filter(opinion_id__in=opinion_ids)
        .order_by()
        .values("opinion_id")
        .annotate(total=Count("opinion_id"))
        .values_list("opinion_id", "total")
    )


def _serialize_opinions(rows, viewer_id):
    ids = [row.pk for row in rows]
    if not ids:
        return []
    counts = dict(reply_counts(ids))
    marks = dict(mark_counts(ids))
    own_marks = dict(
        Representation.objects.filter(opinion_id__in=ids, user_id=viewer_id).values_list(
            "opinion_id", "opinion_revision"
        )
    )
    own_reports = set(
        ContentReport.objects.filter(opinion_id__in=ids, reporter_id=viewer_id).values_list(
            "opinion_id", flat=True
        )
    )
    for row in rows:
        row.published_reply_count = counts.get(row.pk, 0)
        row.mark_count = marks.get(row.pk, 0)
        row.viewer_mark_revision = own_marks.get(row.pk)
        row.viewer_reported = row.pk in own_reports
    return [serialize_opinion(row, viewer_id) for row in rows]


def _require_available(story_id):
    if story_participation_state(story_id) != "AVAILABLE":
        raise StoryUnavailable()


def list_story_opinions(
    *, story_id, viewer_id, position: PositionValue | None = None, cursor=None, limit=20
):
    context = f"story:{story_id};position:{position if position is not None else '*'}"
    watermark, last = _cursor(cursor, OPINION_SCOPE, context, limit)
    with _discussion_snapshot():
        _require_available(story_id)
        query = opinion_rows(story_id, position)
        if watermark is not None:
            query = query.filter(_at_most(watermark), _past(last, newest_first=True))
        rows = list(query[: limit + 1])
        next_cursor = None
        if len(rows) > limit:
            next_cursor = _page_token(
                rows,
                scope=OPINION_SCOPE,
                context=context,
                watermark=watermark or (rows[0].created_at, rows[0].pk),
                limit=limit,
            )
        return DiscussionPage(
            _serialize_opinions(rows[:limit], viewer_id), next_cursor, OPINION_ORDER
        )


def list_opinion_replies(*, opinion_id, viewer_id, cursor=None, limit=20):
    context = f"opinion:{opinion_id}"
    watermark, last = _cursor(cursor, REPLY_SCOPE, context, limit)
    with _discussion_snapshot():
        story_id = Opinion.objects.filter(pk=opinion_id).values_list("story_id", flat=True).first()
        if story_id is None:
            raise ParticipationError("opinion_not_found")
        _require_available(story_id)
        query = reply_rows(opinion_id)
        if watermark is None:
            watermark = query.order_by("-created_at", "-pk").values_list("created_at", "pk").first()
        if watermark is None:
            return DiscussionPage([], None, REPLY_ORDER)
        query = query.filter(_at_most(watermark))
        if last is not None:
            query = query.filter(_past(last, newest_first=False))
        rows = list(
            query.select_related("author")
            .defer(
                "author__password",
                "author__username",
                "author__email",
                "author__first_name",
                "author__last_name",
            )
            .order_by("created_at", "pk")[: limit + 1]
        )
        next_cursor = None
        if len(rows) > limit:
            next_cursor = _page_token(
                rows, scope=REPLY_SCOPE, context=context, watermark=watermark, limit=limit
            )
        rows = rows[:limit]
        own_reports = set(
            ContentReport.objects.filter(
                reply_id__in=[row.pk for row in rows], reporter_id=viewer_id
            ).values_list("reply_id", flat=True)
        )
        return DiscussionPage(
            [serialize_reply(row, viewer_id, reported=row.pk in own_reports) for row in rows],
            next_cursor,
            REPLY_ORDER,
        )
