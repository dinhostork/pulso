"""Celery adapters for interest profiles and Recommendation retention (#138).

Beat always schedules both: the notice promises the limits they enforce. Results
carry counts only, because Celery logs them.
"""

from celery import shared_task
from django.conf import settings

from recommendation.application import profiles

# The budget ends the sweep before the limits do, so a run is never killed in
# the middle of its log. The next run continues with the oldest profiles.
SWEEP_SECONDS = 240
SWEEP_SOFT_TIME_LIMIT_SECONDS = 280
SWEEP_TIME_LIMIT_SECONDS = 300


@shared_task(
    name="recommendation.rebuild_profiles",
    soft_time_limit=SWEEP_SOFT_TIME_LIMIT_SECONDS,
    time_limit=SWEEP_TIME_LIMIT_SECONDS,
)
def rebuild_profiles() -> dict:
    result = profiles.rebuild_profiles(
        limit=settings.RECOMMENDATION_PROFILE_SWEEP_LIMIT, seconds=SWEEP_SECONDS
    )
    return {
        **{outcome.value: count for outcome, count in result.outcomes.items()},
        "failed": result.failed,
        "overdue": result.overdue,
    }


@shared_task(name="recommendation.prune_expired")
def prune_expired() -> dict:
    return profiles.prune_expired()
