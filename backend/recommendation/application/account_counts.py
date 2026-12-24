"""Owner-scoped Recommendation counts for the Accounts deletion workflow."""

from dataclasses import dataclass

from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)


@dataclass(frozen=True)
class AccountRecommendationCounts:
    recommendation_preferences: int
    interest_areas: int
    story_dismissals: int
    interest_profiles: int
    interest_profile_entries: int


def account_recommendation_counts(user_id: int) -> AccountRecommendationCounts:
    return AccountRecommendationCounts(
        recommendation_preferences=RecommendationPreference.objects.filter(user_id=user_id).count(),
        interest_areas=InterestSelection.objects.filter(user_id=user_id).count(),
        story_dismissals=StoryDismissal.objects.filter(user_id=user_id).count(),
        interest_profiles=InterestProfile.objects.filter(user_id=user_id).count(),
        interest_profile_entries=InterestProfileEntry.objects.filter(
            profile__user_id=user_id
        ).count(),
    )
