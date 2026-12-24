"""The reader's preference as the gate of everything Recommendation collects or serves."""

from django.conf import settings

from recommendation.domain.preferences import PreferenceState
from recommendation.models import RecommendationPreference


class PersonalizationRefused(Exception):
    """The account's preference does not allow this now; `code` is the wire code."""

    code = ""


class PersonalizationPaused(PersonalizationRefused):
    code = "personalization_paused"


class NoticeRequired(PersonalizationRefused):
    code = "notice_required"


def lock_active_preference(user_id: int) -> RecommendationPreference:
    """Lock the preference for the caller's transaction, or refuse.

    Pause and reset take the same lock, so nothing can be stored after either
    commits. An account without a row never saw the notice: it is refused, and
    a refused request creates no row. A paused account needs the notice only
    when it resumes, so the pause is reported first.
    """

    preference = (
        RecommendationPreference.objects.select_for_update().filter(user_id=user_id).first()
    )
    if preference is not None and preference.state == PreferenceState.PAUSED:
        raise PersonalizationPaused
    if preference is None or preference.notice_version != settings.RECOMMENDATION_NOTICE_VERSION:
        raise NoticeRequired
    return preference
