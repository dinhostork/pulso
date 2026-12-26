"""Opt-in real-broker check of the profile sweep, retention and the For you read (#138, #142).

Run it like the other smoke checks (see the worker infrastructure section of
backend/README.md); excluded from default `pytest` runs.
"""

import pytest
from celery.exceptions import TimeoutError as CeleryTimeoutError
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from reading.models import Bookmark
from recommendation import tasks
from recommendation.application.preferences import update_preferences
from recommendation.domain.areas import InterestArea
from recommendation.models import InterestProfile
from tests.recommendation.test_ranking_signals import make_vector, story_with

TIMEOUT_SECONDS = 10


@pytest.mark.celery_smoke
@pytest.mark.django_db(transaction=True)
def test_a_worker_builds_the_profile_that_for_you_reads():
    user = get_user_model().objects.create_user(username="smoke")
    update_preferences(user.pk, areas=[InterestArea.HEALTH], acknowledge_notice=True)
    saved, similar = story_with(), story_with()
    for story in (saved, similar):
        make_vector(story)
    Bookmark.objects.create(user=user, story=saved)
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
    entries = InterestProfile.objects.get(user=user).entries.all()
    assert {entry.story_id or entry.area for entry in entries} == {"HEALTH", saved.pk}

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    page = client.get("/api/feed/for-you").json()
    assert page["personalized"]
    reasons = {card["id"]: card["recommendation"]["reason"] for card in page["results"]}
    assert reasons[str(similar.pk)] == "SIMILAR_TO_SAVED"
