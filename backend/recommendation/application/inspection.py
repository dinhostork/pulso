"""Explain the order one account would get now, for an operator (#141). Never writes."""

from collections import Counter
from dataclasses import dataclass

from django.conf import settings

from news.application.story_read import factual_snapshot
from recommendation.application.ordering import LoadedSignals, Order, personal_order
from recommendation.application.preferences import PersonalizationRefused, require_active
from recommendation.domain.preferences import PreferenceState
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.ranking import RankingParameters
from recommendation.models import RecommendationPreference

#: Real refreshes explore with a random seed; a fixed one makes two explanations comparable.
SEED = "explain"


@dataclass(frozen=True)
class Explanation:
    state: PreferenceState
    notice_seen: bool
    #: Why the account gets no order, as the wire code, or None.
    refused: str | None
    #: None when refused: no signal was read.
    order: Order | None = None
    signals: LoadedSignals | None = None


def explain(user_id: int) -> Explanation:
    with factual_snapshot():
        preference = RecommendationPreference.objects.filter(user_id=user_id).first()
        state = PreferenceState(preference.state) if preference else PreferenceState.ACTIVE
        seen = (
            preference is not None
            and preference.notice_version == settings.RECOMMENDATION_NOTICE_VERSION
        )
        try:
            order, signals = personal_order(require_active(preference), seed=SEED)
        except PersonalizationRefused as refusal:
            return Explanation(state, seen, refusal.code)
    return Explanation(state, seen, None, order, signals)


def signal_counts(signals: LoadedSignals) -> dict[str, int]:
    """How many signals of each kind count now."""

    reader = signals.reader
    kinds = Counter(item.kind for item in reader.stories)
    repeated = RankingParameters().repeated_sessions
    return {
        "area": len(reader.areas),
        "saved": kinds[ProfileEntryKind.SAVED],
        "discussed": kinds[ProfileEntryKind.DISCUSSED],
        "read": kinds[ProfileEntryKind.READ],
        "without_vector": sum(item.vector is None for item in reader.stories),
        "dismissed": len(reader.dismissals),
        "repeatedly_shown": sum(count >= repeated for count in reader.exposures.values()),
    }
