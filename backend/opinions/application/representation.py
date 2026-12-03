"""Idempotent, revision-scoped marks unrelated to Position or ordering."""

from dataclasses import dataclass

from django.db import IntegrityError, transaction

from accounts.application.locks import lock_active_account_for_participation
from opinions.application.opinion_locks import lock_opinion_for_discussion
from opinions.application.participation import ParticipationError
from opinions.domain.lifecycle import ContentState
from opinions.models import Opinion, Representation

_MARK_UNIQUE = "opinions_representation_opinion_user_uniq"


@dataclass(frozen=True)
class RepresentationResult:
    opinion_id: int
    represents_me: bool
    represents_count: int
    changed: bool


def _marks_for(opinion_id):
    return Representation.objects.filter(opinion_id=opinion_id)


def _retain_or_insert(own_mark, *, opinion_id, viewer_id, revision):
    # Hold an existing mark through the count, so a concurrent clear of that
    # same mark cannot make a successful set return a count that excludes it.
    for _ in range(3):
        if own_mark.select_for_update().exists():
            return False
        try:
            with transaction.atomic():
                Representation.objects.create(
                    opinion_id=opinion_id, user_id=viewer_id, opinion_revision=revision
                )
            return True
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
                != _MARK_UNIQUE
            ):
                raise
            # The winner may itself have been cleared before a fresh lock.
    if own_mark.select_for_update().exists():
        return False
    raise ParticipationError("representation_conflict")


@transaction.atomic
def represent(*, opinion_id: int, viewer_id: int) -> RepresentationResult:
    if not lock_active_account_for_participation(viewer_id):
        raise ParticipationError("forbidden")
    story_id = Opinion.objects.filter(pk=opinion_id).values_list("story_id", flat=True).first()
    if story_id is None:
        raise ParticipationError("opinion_not_found")
    opinion = lock_opinion_for_discussion(opinion_id, story_id)
    if opinion.state != ContentState.PUBLISHED:
        raise ParticipationError("opinion_not_open")
    if opinion.author_id == viewer_id:
        raise ParticipationError("own_opinion")

    marks = _marks_for(opinion_id)
    created = _retain_or_insert(
        marks.filter(user_id=viewer_id),
        opinion_id=opinion_id,
        viewer_id=viewer_id,
        revision=opinion.revision,
    )
    return RepresentationResult(opinion_id, True, marks.count(), created)


@transaction.atomic
def unrepresent(*, opinion_id: int, viewer_id: int) -> RepresentationResult:
    if not Opinion.objects.filter(pk=opinion_id).exists():
        raise ParticipationError("opinion_not_found")
    marks = _marks_for(opinion_id)
    deleted, _ = marks.filter(user_id=viewer_id).delete()
    return RepresentationResult(opinion_id, False, marks.count(), bool(deleted))
