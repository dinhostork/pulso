"""Flat Reply transactions, with the lock order Story → Opinion → Reply."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from news.application.story_read import lock_story_for_participation
from opinions.application.participation import ParticipationError
from opinions.domain.lifecycle import ContentState
from opinions.models import ContentReport, Opinion, Reply, ReportResolution, ReportState

_REPLY_REQUEST_UNIQUE = "opinions_reply_author_request_uniq"


def _lock_parent(opinion_id, story_id):
    """Take a shared parent lock so removal cannot overtake a reply."""
    lock_story_for_participation(story_id)
    fields = Opinion._meta
    quote = connection.ops.quote_name
    table, pk = quote(fields.db_table), quote(fields.pk.column)
    state = quote(fields.get_field("state").column)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT {state} FROM {table} WHERE {pk} = %s FOR SHARE", [opinion_id])
        parent = cursor.fetchone()
    if parent is None:
        raise ParticipationError("opinion_not_found")
    return parent[0]


def _replay(reply, opinion_id, body):
    if reply.opinion_id != opinion_id or (
        reply.revision == 1 and reply.state != ContentState.DELETED and reply.body != body
    ):
        raise ParticipationError("idempotency_conflict")
    return reply, False


@transaction.atomic
def create_reply(*, opinion_id, author_id, client_request_id, body: str):
    """Create or replay a Reply from already normalized plain text."""
    story_id = Opinion.objects.filter(pk=opinion_id).values_list("story_id", flat=True).first()
    if story_id is None:
        raise ParticipationError("opinion_not_found")
    if _lock_parent(opinion_id, story_id) != ContentState.PUBLISHED:
        raise ParticipationError("opinion_not_open")
    if not get_user_model().objects.filter(pk=author_id, display_name__isnull=False).exists():
        raise ParticipationError("display_name_required")

    keyed = Reply.objects.filter(author_id=author_id, client_request_id=client_request_id)
    if (existing := keyed.first()) is not None:
        return _replay(existing, opinion_id, body)
    try:
        with transaction.atomic():
            reply = Reply.objects.create(
                opinion_id=opinion_id,
                author_id=author_id,
                client_request_id=client_request_id,
                body=body,
                state=ContentState.PUBLISHED,
                state_changed_at=timezone.now(),
            )
    except IntegrityError as exc:
        diag = getattr(exc.__cause__, "diag", None)
        if getattr(diag, "constraint_name", None) != _REPLY_REQUEST_UNIQUE:
            raise
        return _replay(keyed.get(), opinion_id, body)
    return reply, True


def _locked_owned_reply(reply_id, author_id):
    reply = Reply.objects.select_for_update().filter(pk=reply_id).first()
    if reply is None:
        raise ParticipationError("reply_not_found")
    if reply.author_id != author_id:
        raise ParticipationError("forbidden")
    return reply


@transaction.atomic
def edit_reply(*, reply_id, author_id, body: str, expected_revision: int):
    locator = (
        Reply.objects.filter(pk=reply_id).values_list("opinion_id", "opinion__story_id").first()
    )
    if locator is None:
        raise ParticipationError("reply_not_found")
    # Unlike creating a new Reply, editing an existing published Reply is
    # allowed under a removed/deleted parent that still anchors discussion.
    _lock_parent(*locator)
    reply = _locked_owned_reply(reply_id, author_id)
    if reply.state != ContentState.PUBLISHED:
        raise ParticipationError("reply_not_open")
    if reply.body == body:
        return reply, False
    if reply.revision != expected_revision:
        raise ParticipationError("revision_conflict")
    reply.body = body
    reply.revision += 1
    reply.edited_at = timezone.now()
    reply.save(update_fields=["body", "revision", "edited_at", "updated_at"])
    return reply, True


@transaction.atomic
def delete_reply(*, reply_id, author_id):
    # A withdrawal must remain possible even after the Story is archived.
    reply = _locked_owned_reply(reply_id, author_id)
    if reply.state == ContentState.DELETED:
        return False
    now = timezone.now()
    reply.body = ""
    reply.state = ContentState.DELETED
    reply.state_changed_at = now
    reply.save(update_fields=["body", "state", "state_changed_at", "updated_at"])
    ContentReport.objects.filter(reply=reply, state=ReportState.OPEN).update(
        state=ReportState.RESOLVED,
        resolution=ReportResolution.CONTENT_DELETED,
        body_snapshot="",
        resolved_at=now,
        updated_at=now,
    )
    return True
