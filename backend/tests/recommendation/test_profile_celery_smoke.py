"""Opt-in real-broker check of the profile sweep and retention (#138).

Run it like the other smoke checks (see the worker infrastructure section of
backend/README.md); excluded from default `pytest` runs.
"""

import pytest
from celery.exceptions import TimeoutError as CeleryTimeoutError
from django.contrib.auth import get_user_model

from recommendation import tasks
from recommendation.application.preferences import update_preferences
from recommendation.domain.areas import InterestArea
from recommendation.models import InterestProfile

TIMEOUT_SECONDS = 10


@pytest.mark.celery_smoke
@pytest.mark.django_db(transaction=True)
def test_a_worker_builds_the_profile_and_keeps_it():
    user = get_user_model().objects.create_user(username="smoke")
    update_preferences(user.pk, areas=[InterestArea.HEALTH], acknowledge_notice=True)
    try:
        built = tasks.rebuild_profiles.delay().get(timeout=TIMEOUT_SECONDS)
        pruned = tasks.prune_expired.delay().get(timeout=TIMEOUT_SECONDS)
    except CeleryTimeoutError:
        pytest.fail(
            f"No worker consumed the task within {TIMEOUT_SECONDS}s; "
            "start one with the command documented in backend/README.md"
        )
    assert built == {"rebuilt": 1, "failed": 0, "overdue": 0}
    assert pruned == {"profiles": 0, "dismissals": 0}
    (entry,) = InterestProfile.objects.get(user=user).entries.all()
    assert entry.area == "HEALTH"
