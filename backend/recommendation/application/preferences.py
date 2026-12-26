"""The reader's preference: the gate of collection and ranking, and its controls (#131)."""

from collections.abc import Collection
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reading.application.reading_events import erase_reading_history
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.models import (
    InterestProfile,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)


@dataclass(frozen=True)
class ReaderPreferences:
    state: PreferenceState
    #: In the fixed order of `InterestArea`.
    areas: tuple[InterestArea, ...]
    notice_version: int
    notice_seen: bool


class PersonalizationRefused(Exception):
    """The account's preference does not allow this now; `code` is the wire code."""

    code = ""


class PersonalizationPaused(PersonalizationRefused):
    code = "personalization_paused"


class NoticeRequired(PersonalizationRefused):
    code = "notice_required"


def require_active(preference: RecommendationPreference | None) -> RecommendationPreference:
    """Refuse a paused account, or one that has not seen the current notice.

    An account without a row never saw the notice. A paused account needs the
    notice only when it resumes, so the pause is reported first.
    """

    if preference is not None and preference.state == PreferenceState.PAUSED:
        raise PersonalizationPaused
    if preference is None or preference.notice_version != settings.RECOMMENDATION_NOTICE_VERSION:
        raise NoticeRequired
    return preference


def lock_active_preference(user_id: int) -> RecommendationPreference:
    """Lock the preference for the caller's transaction, or refuse.

    Every control takes the same lock, so nothing can be stored after a pause or
    reset commits. A refused request creates no row.
    """

    return require_active(_locked(user_id))


def _locked(user_id: int) -> RecommendationPreference | None:
    return RecommendationPreference.objects.select_for_update().filter(user_id=user_id).first()


def lock_preference(user_id: int) -> RecommendationPreference:
    """Lock the preference for a control, creating the row when it is missing.

    The caller owns the transaction and takes this lock before any other.
    """

    if (preference := _locked(user_id)) is not None:
        return preference
    # Waits for a parallel creation instead of failing on it.
    RecommendationPreference.objects.bulk_create(
        [RecommendationPreference(user_id=user_id)], ignore_conflicts=True
    )
    return RecommendationPreference.objects.select_for_update().get(user_id=user_id)


def _projection(preference: RecommendationPreference | None, areas) -> ReaderPreferences:
    chosen, current = set(areas), settings.RECOMMENDATION_NOTICE_VERSION
    return ReaderPreferences(
        state=PreferenceState(preference.state) if preference else PreferenceState.ACTIVE,
        areas=tuple(area for area in InterestArea if area in chosen),
        notice_version=current,
        notice_seen=preference is not None and preference.notice_version == current,
    )


def chosen_areas(user_id: int):
    return InterestSelection.objects.filter(user_id=user_id).values_list("area", flat=True)


def reader_preferences(user_id: int) -> ReaderPreferences:
    """What the reader chose. Without a row: active, with the notice not yet seen."""

    preference = RecommendationPreference.objects.filter(user_id=user_id).first()
    return _projection(preference, chosen_areas(user_id))


def _replace_areas(user_id: int, wanted: Collection[InterestArea]) -> None:
    stored = set(chosen_areas(user_id))
    if removed := stored - set(wanted):
        InterestSelection.objects.filter(user_id=user_id, area__in=removed).delete()
    InterestSelection.objects.bulk_create(
        InterestSelection(user_id=user_id, area=area.value) for area in wanted if area not in stored
    )


@transaction.atomic
def update_preferences(
    user_id: int,
    *,
    state: PreferenceState | None = None,
    areas: Collection[InterestArea] | None = None,
    acknowledge_notice: bool = False,
) -> ReaderPreferences:
    """Apply the given controls together. What already holds keeps its first time."""

    preference, now, changed = lock_preference(user_id), timezone.now(), []
    if state is not None and state != preference.state:
        preference.state = state.value
        preference.paused_at = now if state is PreferenceState.PAUSED else None
        changed += ["state", "paused_at"]
    current = settings.RECOMMENDATION_NOTICE_VERSION
    if acknowledge_notice and preference.notice_version != current:
        preference.notice_version, preference.notice_seen_at = current, now
        changed += ["notice_version", "notice_seen_at"]
    if changed:
        preference.save(update_fields=changed)
    if areas is not None:
        _replace_areas(user_id, areas)
    return _projection(preference, chosen_areas(user_id))


@transaction.atomic
def reset_recommendation(user_id: int) -> ReaderPreferences:
    """Forget every signal now.

    Bookmarks and Opinions stay, but `signals_since` stops the earlier ones from
    counting. A pause and the notice record are not signals, so they stay too.
    """

    preference = lock_preference(user_id)
    for model in (InterestSelection, StoryDismissal, InterestProfile):
        model.objects.filter(user_id=user_id).delete()
    erase_reading_history(user_id)
    preference.signals_since = timezone.now()
    preference.save(update_fields=["signals_since"])
    return _projection(preference, ())
