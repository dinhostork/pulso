"""Builders for Recommendation rows; the services that write them come later."""

from django.utils import timezone

from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)

SIGNATURE = "a" * 64


def make_profile(user, **changes):
    values = {
        "input_signature": SIGNATURE,
        "profile_key": "profile-v1",
        "computed_at": timezone.now(),
    }
    return InterestProfile.objects.create(user=user, **(values | changes))


def make_entry(profile, *, story=None, area=None, **changes):
    values = {
        "kind": "AREA" if area else "SAVED",
        "base_weight": 1.0,
        "evidence_at": None if area else timezone.now(),
    }
    return InterestProfileEntry.objects.create(
        profile=profile, story=story, area=area, **(values | changes)
    )


def make_every_row(user, story):
    """One row in every Recommendation table, with one entry of each target."""

    RecommendationPreference.objects.create(user=user)
    InterestSelection.objects.create(user=user, area="HEALTH")
    StoryDismissal.objects.create(user=user, story=story)
    profile = make_profile(user)
    make_entry(profile, area="HEALTH")
    make_entry(profile, story=story)
