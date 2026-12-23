"""Opinion Core reports and audited moderation. Reporters stay private."""

import logging
from dataclasses import dataclass
from typing import Literal

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from accounts.application import reset_display_name
from accounts.application.locks import lock_active_account_for_participation
from accounts.models import User
from opinions.application.discussion_state import mark_discussion_stale
from opinions.application.opinion_locks import lock_opinion_for_discussion
from opinions.application.participation import ParticipationError
from opinions.domain.lifecycle import ContentState, PositionEventKind, PositionState
from opinions.models import (
    ContentReport,
    ModerationAction,
    ModerationActionKind,
    Opinion,
    Position,
    PositionEvent,
    Reply,
    ReportReason,
    ReportResolution,
    ReportState,
)

logger = logging.getLogger("pulso.opinions.moderation")
type TargetKind = Literal["opinion", "reply"]
_TARGET_MODELS = {"opinion": Opinion, "reply": Reply}


@dataclass(frozen=True)
class ReportResult:
    reason: str
    outcome: str


def _not_found(kind):
    return ParticipationError(f"{kind}_not_found")


def _locked_for_report(kind: TargetKind, target_id: int):
    if kind == "opinion":
        opinion_id = target_id
        story_id = Opinion.objects.filter(pk=target_id).values_list("story_id", flat=True).first()
        if story_id is None:
            raise _not_found(kind)
    else:
        locator = (
            Reply.objects.filter(pk=target_id)
            .values_list("opinion_id", "opinion__story_id")
            .first()
        )
        if locator is None:
            raise _not_found(kind)
        opinion_id, story_id = locator

    lock_opinion_for_discussion(opinion_id, story_id)
    if kind == "reply":
        quote = connection.ops.quote_name
        table = quote(Reply._meta.db_table)
        pk = quote(Reply._meta.pk.column)
        with connection.cursor() as cursor:
            cursor.execute(f"SELECT {pk} FROM {table} WHERE {pk} = %s FOR SHARE", [target_id])
            if cursor.fetchone() is None:
                raise _not_found(kind)
    return _TARGET_MODELS[kind].objects.get(pk=target_id)


@transaction.atomic
def report_content(*, kind: TargetKind, target_id: int, reporter_id: int, reason: ReportReason):
    if not lock_active_account_for_participation(reporter_id):
        raise ParticipationError("forbidden")
    target = _locked_for_report(kind, target_id)
    if target.state != ContentState.PUBLISHED:
        raise ParticipationError("content_not_open")
    if target.author_id == reporter_id:
        raise ParticipationError("own_content")
    identity = {f"{kind}_id": target_id, "reporter_id": reporter_id}
    locked = ContentReport.objects.select_for_update().filter(**identity)
    report = locked.first()
    if report is None:
        try:
            with transaction.atomic():
                ContentReport.objects.create(
                    **identity,
                    reason=reason,
                    state=ReportState.OPEN,
                    target_revision=target.revision,
                    body_snapshot=target.body,
                )
            return ReportResult(reason, "created")
        except IntegrityError as exc:
            named = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if named != f"opinions_report_reporter_{kind}_uniq":
                raise
            report = locked.get()
    if report.state == ReportState.OPEN and report.reason != reason:
        report.reason = reason
        report.save(update_fields=["reason", "updated_at"])
        return ReportResult(reason, "updated")
    return ReportResult(report.reason, "existing")


def _operator_fields(actor: User, reason: str, note: str):
    if not actor.pk or not actor.is_active or not actor.is_staff:
        raise ParticipationError("invalid_operator")
    return {"actor": actor, "actor_label": actor.username, "reason": reason, "note": note}


def _operator_log(operation, outcome, count):
    # Emit metadata only after the transaction has actually committed.
    transaction.on_commit(
        lambda: logger.info(
            "moderation", extra={"operation": operation, "outcome": outcome, "count": count}
        )
    )


def _operator_target(kind: TargetKind, target_id: int, *, lock_position: bool):
    model = _TARGET_MODELS[kind]
    target = model.objects
    position = None
    if kind == "opinion" and lock_position:
        locator = target.filter(pk=target_id).values("author_id", "story_id").first()
        if locator is None:
            raise _not_found(kind)
        position = (
            Position.objects.select_for_update()
            .filter(
                user_id=locator["author_id"],
                story_id=locator["story_id"],
            )
            .first()
        )
    # NO KEY UPDATE keeps a refresh's foreign-key checks on the Opinion compatible (#90).
    locked = target.select_for_update(no_key=True).filter(pk=target_id).first()
    if locked is None:
        raise _not_found(kind)
    return locked, position


def _require_content_state(target, state):
    if target.state != state:
        raise ParticipationError(
            "content_not_open" if state == ContentState.PUBLISHED else "content_not_removed"
        )


def _transition_position(position, target, *, before, after, event, now):
    if position is None or position.state != before or position.value != target.position:
        raise ParticipationError("position_inconsistent")
    position.state = after
    position.changed_at = now
    position.save(update_fields=["state", "changed_at", "updated_at"])
    PositionEvent.objects.create(
        position=position,
        kind=event,
        from_value=position.value,
        to_value=position.value,
        occurred_at=now,
    )


def _set_content_state(target, state, now):
    target.state = state
    target.state_changed_at = now
    target.save(update_fields=["state", "state_changed_at", "updated_at"])


def _resolve_reports(kind, target_id, resolution, now):
    return ContentReport.objects.filter(state=ReportState.OPEN, **{f"{kind}_id": target_id}).update(
        state=ReportState.RESOLVED,
        resolution=resolution,
        body_snapshot="",
        resolved_at=now,
        updated_at=now,
    )


def preview_moderation(action, *, kind: TargetKind, target_id: int):
    """Validate the requested state and count affected reports without any writes."""
    target = _TARGET_MODELS[kind].objects.filter(pk=target_id).first()
    if target is None:
        raise _not_found(kind)
    if action == "remove":
        _require_content_state(target, ContentState.PUBLISHED)
    elif action == "restore":
        _require_content_state(target, ContentState.REMOVED)
    return (
        ContentReport.objects.filter(state=ReportState.OPEN, **{f"{kind}_id": target_id}).count()
        if action in {"remove", "dismiss"}
        else 0
    )


@transaction.atomic
def remove_content(
    *, kind: TargetKind, target_id: int, reason: str, actor: User, note: str = ""
) -> int:
    fields = _operator_fields(actor, reason, note)
    target, position = _operator_target(kind, target_id, lock_position=True)
    _require_content_state(target, ContentState.PUBLISHED)
    now = timezone.now()
    if kind == "opinion":
        mark_discussion_stale(target.story_id)
        _transition_position(
            position,
            target,
            before=PositionState.ACTIVE,
            after=PositionState.SUSPENDED,
            event=PositionEventKind.SUSPENDED,
            now=now,
        )
    _set_content_state(target, ContentState.REMOVED, now)
    count = _resolve_reports(kind, target_id, ReportResolution.ACTIONED, now)
    ModerationAction.objects.create(action=ModerationActionKind.REMOVE, **{kind: target}, **fields)
    _operator_log("content_remove", "removed", count)
    return count


@transaction.atomic
def restore_content(
    *, kind: TargetKind, target_id: int, reason: str, actor: User, note: str = ""
) -> int:
    fields = _operator_fields(actor, reason, note)
    target, position = _operator_target(kind, target_id, lock_position=True)
    _require_content_state(target, ContentState.REMOVED)
    now = timezone.now()
    if kind == "opinion":
        mark_discussion_stale(target.story_id)
        _transition_position(
            position,
            target,
            before=PositionState.SUSPENDED,
            after=PositionState.ACTIVE,
            event=PositionEventKind.REINSTATED,
            now=now,
        )
    _set_content_state(target, ContentState.PUBLISHED, now)
    ModerationAction.objects.create(action=ModerationActionKind.RESTORE, **{kind: target}, **fields)
    _operator_log("content_restore", "restored", 1)
    return 0


@transaction.atomic
def dismiss_reports(
    *, kind: TargetKind, target_id: int, reason: str, actor: User, note: str = ""
) -> int:
    fields = _operator_fields(actor, reason, note)
    target, _ = _operator_target(kind, target_id, lock_position=False)
    count = _resolve_reports(kind, target_id, ReportResolution.DISMISSED, timezone.now())
    ModerationAction.objects.create(
        action=ModerationActionKind.DISMISS_REPORTS, **{kind: target}, **fields
    )
    _operator_log("reports_dismiss", "dismissed", count)
    return count


@transaction.atomic
def reset_author_display_name(*, user: User, actor: User, note: str = "") -> None:
    fields = _operator_fields(actor, "", note)
    reset_display_name(user)
    ModerationAction.objects.create(
        action=ModerationActionKind.RESET_DISPLAY_NAME, target_user=user, **fields
    )
    _operator_log("display_name_reset", "reset", 1)
