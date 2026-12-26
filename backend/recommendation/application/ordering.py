"""Compose one reader's order: signals, candidates and the configured ranker (#140).

`docs/architecture/recommendation.md` ("Ranking") lists the steps. Everything is
read here and handed to the pure ranking functions; nothing is written.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from django.conf import settings
from django.utils import timezone

from news.application.ranking_reads import RankingCandidates, ranking_candidates, story_vectors
from reading.application.ranking_signals import for_you_exposures
from recommendation.application.area_vectors import area_vectors
from recommendation.application.dismissals import dismissed_story_ids
from recommendation.application.profiles import load_profile
from recommendation.application.ranking_model import ranking_model
from recommendation.domain.ranking import (
    RULE_WEIGHTS,
    Ranking,
    RankingParameters,
    rank,
    ranking_key,
)
from recommendation.domain.signals import Candidate, Dismissal, ReaderSignals, StorySignal
from recommendation.models import RecommendationPreference

CANDIDATE_LIMIT = 300
ORDER_LIMIT = 200
#: Every dismissed Story is hidden; only the latest ones also lower similar Stories.
SIMILAR_DISMISSALS = 50
#: More Stories than one reader can have seen three times among the candidates.
EXPOSURE_LIMIT = 1000


class Ranker(StrEnum):
    """The values of `RECOMMENDATION_RANKER`."""

    MODEL = "model"
    RULE = "rule"


@dataclass(frozen=True)
class LoadedSignals:
    reader: ReaderSignals
    #: False when the stored profile was missing or stale.
    profile_stored: bool


@dataclass(frozen=True)
class Order:
    ranking: Ranking
    #: The ranker that was used.
    ranker: Ranker
    ranking_key: str
    #: Why the rule replaced the configured model, or None.
    fallback_reason: str | None
    candidate_count: int


def load_signals(preference: RecommendationPreference, *, model_key: str) -> LoadedSignals:
    """What one active account did, with vectors of `model_key`.

    Raises `PersonalizationRefused` before reading any signal.
    """

    profile = load_profile(preference)
    user_id, entries = preference.user_id, profile.entries
    window = timezone.now() - timedelta(days=settings.READING_IMPRESSION_RETENTION_DAYS)
    dismissed = dismissed_story_ids(user_id)
    exposures = for_you_exposures(
        user_id=user_id,
        since=max(window, preference.signals_since or window),
        limit=EXPOSURE_LIMIT,
    )
    vectors = story_vectors(
        {item.story_id for item in entries.stories} | set(dismissed[:SIMILAR_DISMISSALS]),
        model_key=model_key,
    )
    return LoadedSignals(
        reader=ReaderSignals(
            areas=entries.areas,
            stories=tuple(
                StorySignal(
                    kind=item.kind,
                    story_id=item.story_id,
                    weight=item.base_weight,
                    evidence_at=item.evidence_at,
                    vector=vectors.get(item.story_id),
                )
                for item in entries.stories
            ),
            dismissals=tuple(Dismissal(pk, vectors.get(pk)) for pk in dismissed),
            exposures={item.story_id: item.sessions for item in exposures},
        ),
        profile_stored=profile.stored,
    )


def order_candidates(
    candidates: RankingCandidates,
    reader: ReaderSignals,
    *,
    now: datetime,
    seed: int | str,
    ranker: Ranker,
) -> Order:
    """Rank with the model or the rule. A model that cannot be used falls back to the rule."""

    weights = fallback_reason = None
    if ranker is Ranker.MODEL:
        model = ranking_model(candidates.model_key)
        weights, fallback_reason = model.weights, model.problem
    areas, parameters = area_vectors(candidates.model_key), RankingParameters()
    ranking = rank(
        [
            Candidate(
                story_id=item.story_id,
                created_at=item.created_at,
                published_at=item.published_at,
                source_ids=item.source_ids,
                vector=item.vector,
            )
            for item in candidates.stories
        ],
        reader,
        areas=None if areas is None else areas.matrix,
        now=now,
        seed=seed,
        limit=ORDER_LIMIT,
        parameters=parameters,
        weights=RULE_WEIGHTS if weights is None else weights,
    )
    return Order(
        ranking=ranking,
        ranker=Ranker.RULE if weights is None else Ranker.MODEL,
        ranking_key=ranking_key(parameters, areas and areas.areas_key, weights),
        fallback_reason=fallback_reason,
        candidate_count=len(candidates.stories),
    )


def personal_order(
    preference: RecommendationPreference, *, seed: int | str
) -> tuple[Order, LoadedSignals]:
    """The order one active account gets now. The caller holds the snapshot."""

    candidates = ranking_candidates(limit=CANDIDATE_LIMIT)
    signals = load_signals(preference, model_key=candidates.model_key)
    order = order_candidates(
        candidates,
        signals.reader,
        now=timezone.now(),
        seed=seed,
        ranker=Ranker(settings.RECOMMENDATION_RANKER),
    )
    return order, signals
