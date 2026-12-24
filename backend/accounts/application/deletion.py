"""Coordinate terminal account deletion across module boundaries."""

from dataclasses import dataclass

from django.db import transaction

from accounts.models import User
from opinions.application.erasure import (
    DiscussionErasureError,
    ErasureSummary,
    erase_discussion_participation,
    preview_discussion_erasure,
)
from reading.application.account_counts import AccountReadingCounts, account_reading_counts
from recommendation.application.account_counts import (
    AccountRecommendationCounts,
    account_recommendation_counts,
)


class AccountDeletionFailed(RuntimeError):
    """Deletion could not safely complete."""


class AccountDeletionRefused(Exception):
    """The requested account is not eligible for deletion."""


@dataclass(frozen=True)
class AccountDeletionSummary:
    discussion: ErasureSummary
    reading: AccountReadingCounts
    recommendation: AccountRecommendationCounts


def _lock_target(user: User, *, allow_superuser: bool) -> User:
    locked = User.objects.select_for_update().filter(pk=user.pk).first()
    if locked is None:
        raise AccountDeletionRefused("The target account does not exist.")
    if locked.is_superuser and not allow_superuser:
        raise AccountDeletionRefused("Refusing to delete a superuser without --allow-superuser.")
    return locked


@transaction.atomic
def preview_account_deletion(
    user: User, *, allow_superuser: bool = False
) -> AccountDeletionSummary:
    locked = _lock_target(user, allow_superuser=allow_superuser)
    return AccountDeletionSummary(
        discussion=preview_discussion_erasure(locked),
        reading=account_reading_counts(locked.pk),
        recommendation=account_recommendation_counts(locked.pk),
    )


@transaction.atomic
def delete_account(user: User, *, allow_superuser: bool = False) -> AccountDeletionSummary:
    locked = _lock_target(user, allow_superuser=allow_superuser)
    reading = account_reading_counts(locked.pk)
    recommendation = account_recommendation_counts(locked.pk)
    try:
        discussion = erase_discussion_participation(locked)
    except DiscussionErasureError as exc:
        raise AccountDeletionFailed("Discussion state needs repair.") from exc
    # FK policies remove private state and null references only after erasure.
    locked.delete()
    return AccountDeletionSummary(
        discussion=discussion, reading=reading, recommendation=recommendation
    )
