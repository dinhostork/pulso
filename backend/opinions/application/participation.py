"""Transactional Opinion writes; lock Story, Position, Opinion, then DiscussionState."""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.application.locks import lock_active_account_for_participation
from news.application.story_read import (
    lock_story_for_participation,
    story_participation_state,
)
from opinions.application.discussion_state import mark_discussion_stale, purge_derived
from opinions.domain.lifecycle import ContentState, PositionEventKind, PositionState, PositionValue
from opinions.models import (
    ContentReport,
    ModerationAction,
    ModerationActionKind,
    Opinion,
    Position,
    PositionEvent,
    ReportResolution,
    ReportState,
    Representation,
)
from opinions.serializers import opinion_projection, serialize_opinion, utc_string

_LIVE = (ContentState.PUBLISHED, ContentState.REMOVED)


class ParticipationError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _constraint(exc: IntegrityError) -> str | None:
    return getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)


def _position_lock(story_id, author_id):
    return Position.objects.select_for_update().filter(story_id=story_id, user_id=author_id)


def _ensure_position(story_id, author_id, value, now):
    locked = _position_lock(story_id, author_id)
    current = locked.first()
    if current is not None:
        return current
    try:
        with transaction.atomic():
            return Position.objects.create(
                story_id=story_id,
                user_id=author_id,
                value=value,
                state=PositionState.WITHDRAWN,
                declared_at=now,
                changed_at=now,
            )
    except IntegrityError as exc:
        if _constraint(exc) != "opinions_position_user_story_uniq":
            raise
        return locked.get()


def _event(position, kind, previous, next_value, now):
    PositionEvent.objects.create(
        position=position, kind=kind, from_value=previous, to_value=next_value, occurred_at=now
    )


def _activate(position, value, now):
    if position.state == PositionState.WITHDRAWN:
        _event(position, PositionEventKind.DECLARED, None, value, now)
        position.declared_at = now
    elif position.value != value:
        _event(position, PositionEventKind.CHANGED, position.value, value, now)
    elif position.state == PositionState.ACTIVE:
        return
    position.value = value
    position.state = PositionState.ACTIVE
    position.changed_at = now
    position.save(update_fields=["value", "state", "declared_at", "changed_at", "updated_at"])


def _replay(existing, story_id, value, body):
    if existing.story_id != story_id or (
        existing.revision == 1
        and existing.state != ContentState.DELETED
        and (existing.position != value or existing.body != body)
    ):
        raise ParticipationError("idempotency_conflict")
    return existing, False


@transaction.atomic
def publish_opinion(*, author_id, story_id, client_request_id, value: PositionValue, body: str):
    if not lock_active_account_for_participation(author_id):
        raise ParticipationError("forbidden")
    lock_story_for_participation(story_id)
    now = timezone.now()
    position = _ensure_position(story_id, author_id, value, now)
    authored = Opinion.objects.filter(author_id=author_id)
    request_match = authored.filter(client_request_id=client_request_id)
    if (existing := request_match.first()) is not None:
        return _replay(existing, story_id, value, body)
    if authored.filter(story_id=story_id, state__in=_LIVE).exists():
        raise ParticipationError("opinion_exists")
    if not get_user_model().objects.filter(pk=author_id, display_name__isnull=False).exists():
        raise ParticipationError("display_name_required")
    try:
        with transaction.atomic():
            opinion = authored.create(
                author_id=author_id,
                story_id=story_id,
                client_request_id=client_request_id,
                position=value,
                body=body,
                state=ContentState.PUBLISHED,
                state_changed_at=now,
            )
    except IntegrityError as exc:
        match _constraint(exc):
            case "opinions_opinion_author_request_uniq":
                return _replay(request_match.get(), story_id, value, body)
            case "opinions_opinion_live_author_story_uniq":
                raise ParticipationError("opinion_exists") from None
            case _:
                raise
    mark_discussion_stale(story_id)
    _activate(position, value, now)
    return opinion, True


def _locator(opinion_id):
    locator = Opinion.objects.filter(pk=opinion_id).values("story_id", "author_id").first()
    if locator is None:
        raise ParticipationError("opinion_not_found")
    return locator


def _owned_locked_opinion(opinion_id, author_id, locator):
    position = _position_lock(locator["story_id"], locator["author_id"]).first()
    # NO KEY UPDATE, not UPDATE: a refresh holding DiscussionState inserts derived
    # rows whose foreign-key checks take FOR KEY SHARE on this Opinion (#90).
    opinion = Opinion.objects.select_for_update(no_key=True).get(pk=opinion_id)
    if opinion.author_id != author_id:
        raise ParticipationError("forbidden")
    return opinion, position


@transaction.atomic
def edit_opinion(*, opinion_id, author_id, value: PositionValue, body: str, expected_revision: int):
    locator = _locator(opinion_id)
    lock_story_for_participation(locator["story_id"])
    opinion, position = _owned_locked_opinion(opinion_id, author_id, locator)
    if opinion.state != ContentState.PUBLISHED:
        raise ParticipationError("opinion_not_open")
    if (opinion.position, opinion.body) == (value, body):
        return opinion, False
    if opinion.revision != expected_revision:
        raise ParticipationError("revision_conflict")
    mark_discussion_stale(opinion.story_id)
    now = timezone.now()
    opinion.position = value
    opinion.body = body
    opinion.revision += 1
    opinion.edited_at = now
    opinion.save(update_fields=["position", "body", "revision", "edited_at", "updated_at"])
    if position.value != value:
        _activate(position, value, now)
    return opinion, True


@transaction.atomic
def delete_opinion(*, opinion_id, author_id):
    opinion, position = _owned_locked_opinion(opinion_id, author_id, _locator(opinion_id))
    if opinion.state == ContentState.DELETED:
        return False
    purge_derived([opinion.pk], opinion.story_id)
    _erase_locked_opinion(opinion, position)
    return True


def _erase_locked_opinion(opinion, position):
    """Withdraw the text and its leaf rows; the caller has already purged derived rows."""
    now = timezone.now()
    opinion.body = ""
    opinion.position = None
    opinion.state = ContentState.DELETED
    opinion.state_changed_at = now
    opinion.save(update_fields=["body", "position", "state", "state_changed_at", "updated_at"])
    Representation.objects.filter(opinion=opinion).delete()
    ContentReport.objects.filter(opinion=opinion, state=ReportState.OPEN).update(
        state=ReportState.RESOLVED,
        resolution=ReportResolution.CONTENT_DELETED,
        body_snapshot="",
        resolved_at=now,
        updated_at=now,
    )
    previous = position.value
    position.state = PositionState.WITHDRAWN
    position.changed_at = now
    position.save(update_fields=["state", "changed_at", "updated_at"])
    _event(position, PositionEventKind.WITHDRAWN, previous, None, now)


@transaction.atomic
def participation_for_viewer(*, story_id, viewer):
    available = story_participation_state(story_id) == "AVAILABLE"
    position = (
        Position.objects.filter(
            story_id=story_id,
            user_id=viewer.pk,
            state__in=(PositionState.ACTIVE, PositionState.SUSPENDED),
        )
        .values_list("value", flat=True)
        .first()
    )
    own = opinion_projection(viewer.pk).filter(story_id=story_id, author_id=viewer.pk)
    opinion = own.filter(state__in=_LIVE).order_by("-created_at", "-pk").first()
    if opinion is None:
        opinion = own.order_by("-created_at", "-pk").first()
    state = opinion.state if opinion is not None else None
    if not available:
        blocked_reason = "story_unavailable"
    elif state == ContentState.REMOVED:
        blocked_reason = "opinion_removed"
    elif state == ContentState.PUBLISHED:
        blocked_reason = "opinion_exists"
    elif viewer.display_name is None:
        blocked_reason = "display_name_required"
    else:
        blocked_reason = None
    projected = serialize_opinion(opinion, viewer.pk) if opinion is not None else None
    if state == ContentState.REMOVED:
        removal = (
            ModerationAction.objects.filter(opinion=opinion, action=ModerationActionKind.REMOVE)
            .order_by("-created_at", "-pk")
            .first()
        )
        projected["body"] = opinion.body
        projected["moderation"] = {
            "reason": removal.reason if removal is not None else None,
            "removed_at": utc_string(
                removal.created_at if removal is not None else opinion.state_changed_at
            ),
        }
    return {
        "story_id": str(story_id),
        "story_available": available,
        "can_publish": blocked_reason is None,
        "blocked_reason": blocked_reason,
        "position": position,
        "opinion": projected,
    }
