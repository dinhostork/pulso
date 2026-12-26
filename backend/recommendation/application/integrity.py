"""Read-only checks of private Recommendation rows and of the ranking files (#141).

Counts only: a finding never names an account, a Story or an area. Errors mean a
broken promise or invariant. A profile that waits for the next sweep, and a row
that expired within the last day, are normal and are not errors.
"""

from collections import Counter
from collections.abc import Iterator
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from news.application.ranking_reads import ranking_model_key
from reading.application.reading_events import rows_past_retention
from recommendation.application.area_vectors import area_vectors
from recommendation.application.dismissals import dismissal_cutoff
from recommendation.application.ordering import Ranker
from recommendation.application.profiles import (
    ProfileCheck,
    active_accounts,
    check_profile,
    signal_snapshot,
)
from recommendation.application.ranking_model import ranking_model
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)

#: Sweeps run every hour. A day also covers a host that is off at night.
GRACE = timedelta(days=1)
BATCH_SIZE = 200


def _unknown_areas(model):
    return model.objects.exclude(area=None).exclude(area__in=[area.value for area in InterestArea])


def _profile_checks() -> Iterator[ProfileCheck]:
    """One check for each stored profile of an active account, in bounded batches."""

    # The rules cannot read an unknown area; it is a finding of its own.
    unreadable = Q(user_id__in=_unknown_areas(InterestSelection).values("user_id")) | Q(
        user_id__in=_unknown_areas(InterestProfileEntry).values("profile__user_id")
    )
    accounts = active_accounts().filter(built_at__isnull=False).exclude(unreadable)
    last = 0
    while True:
        with signal_snapshot():
            batch = list(accounts.filter(user_id__gt=last).order_by("user_id")[:BATCH_SIZE])
            profiles = {
                profile.user_id: profile
                for profile in InterestProfile.objects.filter(
                    user_id__in=[preference.user_id for preference in batch]
                )
            }
            stale_since = timezone.now() - GRACE
            checks = [
                check_profile(preference, profiles[preference.user_id], stale_since=stale_since)
                for preference in batch
            ]
        yield from checks
        if len(batch) < BATCH_SIZE:
            return
        last = batch[-1].user_id


def _retention_errors() -> dict[str, int]:
    now = timezone.now()
    cutoff = now - timedelta(days=settings.RECOMMENDATION_PROFILE_RETENTION_DAYS) - GRACE
    paused = RecommendationPreference.objects.filter(
        state=PreferenceState.PAUSED.value, paused_at__lt=cutoff
    ).values("user_id")
    reading = rows_past_retention(grace=GRACE)
    return {
        "profile_of_account_paused_too_long": InterestProfile.objects.filter(
            user_id__in=paused
        ).count(),
        "profile_past_retention": InterestProfile.objects.filter(computed_at__lt=cutoff)
        .exclude(user_id__in=paused)
        .count(),
        "dismissal_past_retention": StoryDismissal.objects.filter(
            created_at__lt=dismissal_cutoff() - GRACE
        ).count(),
        "reading_event_past_retention": reading["reading_events"],
        "feed_impression_past_retention": reading["feed_impressions"],
    }


def audit() -> tuple[dict[str, int], dict[str, int]]:
    """Errors and informational counts, by name."""

    found = Counter()
    for check in _profile_checks():
        found["without_signal"] += check.without_signal
        found["past_window"] += check.past_window
        found["different"] += check.different
        found["stale"] += check.stale
    model_key = ranking_model_key()
    unusable = ranking_model(model_key).problem is not None
    wanted = settings.RECOMMENDATION_RANKER == Ranker.MODEL
    errors = {
        "profile_entry_without_signal": found["without_signal"],
        "profile_entry_past_its_window": found["past_window"],
        "profile_entry_different_from_signal": found["different"],
        **_retention_errors(),
        "unknown_area": _unknown_areas(InterestSelection).count()
        + _unknown_areas(InterestProfileEntry).count(),
        "ranking_model_unusable": int(wanted and unusable),
        "area_vectors_missing": int(area_vectors(model_key) is None),
    }
    information = {
        "stale_profile": found["stale"],
        "active_account_without_recent_profile": active_accounts()
        .filter(Q(built_at=None) | Q(built_at__lt=timezone.now() - GRACE))
        .count(),
    }
    return errors, information
