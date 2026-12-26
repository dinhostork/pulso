"""Serve For you: freeze an order on the first page, follow it afterwards (#140).

Each page is one read-only snapshot, so it cannot mix signals, candidates and
cards of different moments, and it cannot write. If ranking fails the error
reaches the client; the order is never replaced by another one silently.
"""

import logging
import secrets
import time
from dataclasses import dataclass

from news.application.story_read import DEFAULT_PAGE_SIZE, StoryCardDTO, factual_snapshot
from reading.application.feed import ordered_cards_for_viewer
from recommendation.application import for_you_cursor
from recommendation.application.dismissals import dismissed_story_ids
from recommendation.application.for_you_cursor import FrozenOrder
from recommendation.application.ordering import personal_order
from recommendation.application.preferences import require_active
from recommendation.domain.ranking import Place, RankedCard
from recommendation.models import RecommendationPreference

logger = logging.getLogger("pulso.recommendation.for_you")


@dataclass(frozen=True)
class ForYouCard:
    story: StoryCardDTO
    bookmarked: bool
    ranked: RankedCard


@dataclass(frozen=True)
class ForYouPage:
    personalized: bool
    cards: tuple[ForYouCard, ...]
    next_cursor: str | None


def _order_facts(order, signals) -> dict:
    """What the log says about a new order: counts and versions, never a Story or an area."""

    ranking = order.ranking
    return {
        "candidate_count": order.candidate_count,
        "ranker": order.ranker,
        "fallback_reason": order.fallback_reason,
        "profile_stored": signals.profile_stored,
        "affinity_count": ranking.filled.get(Place.AFFINITY, 0),
        "recent_count": ranking.filled.get(Place.RECENT, 0),
        "exploration_count": ranking.filled.get(Place.EXPLORATION, 0),
        "affinity_shortfall": ranking.shortfalls.get(Place.AFFINITY, 0),
        "exploration_shortfall": ranking.shortfalls.get(Place.EXPLORATION, 0),
    }


def for_you_page(
    *,
    user,
    cursor: str | None = None,
    limit: int = DEFAULT_PAGE_SIZE,
    seed: int | str | None = None,
) -> ForYouPage:
    """One page. `seed` picks the exploration Stories; each refresh gets a new one.

    Raises `PersonalizationRefused`, also in the middle of a chain, and
    `InvalidCursor`.
    """

    started = time.monotonic()
    with factual_snapshot():
        preference = require_active(
            RecommendationPreference.objects.filter(user_id=user.pk).first()
        )
        binding = {
            "user_id": user.pk,
            "page_size": limit,
            "signals_since": preference.signals_since,
        }
        if cursor is None:
            order, signals = personal_order(
                preference, seed=secrets.token_hex(8) if seed is None else seed
            )
            frozen = FrozenOrder(order.ranking.cards, order.ranking.personalized, order.ranking_key)
            facts = {"operation": "for_you_order", **_order_facts(order, signals)}
        else:
            frozen = for_you_cursor.decode(cursor, **binding)
            # A Story dismissed after the order was frozen.
            hidden = set(dismissed_story_ids(user.pk))
            frozen = FrozenOrder(
                tuple(card for card in frozen.cards if card.story_id not in hidden),
                frozen.personalized,
                frozen.ranking_key,
            )
            facts = {"operation": "for_you_page"}
        ranked = {card.story_id: card for card in frozen.cards}
        page = ordered_cards_for_viewer(user=user, story_ids=tuple(ranked), limit=limit)
    next_cursor = None
    if page.remaining:
        rest = FrozenOrder(
            tuple(ranked[pk] for pk in page.remaining), frozen.personalized, frozen.ranking_key
        )
        next_cursor = for_you_cursor.encode(rest, **binding)
    logger.info(
        "For you page served",
        extra={
            **facts,
            "outcome": "success",
            "personalized": frozen.personalized,
            "ranking_key": frozen.ranking_key,
            "count": len(page.cards),
            "duration_ms": round((time.monotonic() - started) * 1000),
        },
    )
    return ForYouPage(
        personalized=frozen.personalized,
        cards=tuple(
            ForYouCard(card, int(card.id) in page.bookmarked, ranked[int(card.id)])
            for card in page.cards
        ),
        next_cursor=next_cursor,
    )
