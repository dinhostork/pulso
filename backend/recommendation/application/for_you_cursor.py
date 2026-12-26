"""The cursor that holds the rest of a frozen For you order (#140).

Signed, not encrypted: it shows readers their own order and reasons, so a
deployment must not log the query string. The server keeps no copy.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.core import signing
from django.utils import timezone

from recommendation.domain.areas import InterestArea
from recommendation.domain.ranking import RankedCard, Reason

VERSION = 1
MAX_AGE = timedelta(hours=24)
_SALT = "pulso.recommendation.for-you-cursor.v1"

#: One character for each card. A stored cursor outlives a deployment, so a code never changes
#: its meaning without a new `VERSION`.
_CODES: dict[str, tuple[Reason | None, InterestArea | None]] = {
    "-": (None, None),
    "s": (Reason.SIMILAR_TO_SAVED, None),
    "d": (Reason.SIMILAR_TO_DISCUSSED, None),
    "o": (Reason.SIMILAR_TO_READ, None),
    "r": (Reason.RECENT, None),
    "e": (Reason.EXPLORATION, None),
    "P": (Reason.INTEREST_AREA, InterestArea.WORLD_POLITICS),
    "W": (Reason.INTEREST_AREA, InterestArea.WAR_CONFLICT),
    "J": (Reason.INTEREST_AREA, InterestArea.CRIME_JUSTICE),
    "B": (Reason.INTEREST_AREA, InterestArea.BUSINESS_ECONOMY),
    "T": (Reason.INTEREST_AREA, InterestArea.TECHNOLOGY),
    "S": (Reason.INTEREST_AREA, InterestArea.SCIENCE_ENVIRONMENT),
    "H": (Reason.INTEREST_AREA, InterestArea.HEALTH),
    "C": (Reason.INTEREST_AREA, InterestArea.CULTURE_SPORT),
}
_CODE_OF = {meaning: code for code, meaning in _CODES.items()}


class InvalidCursor(ValueError):
    """Altered, expired, or made for another account, page size, or time before a reset."""


@dataclass(frozen=True)
class FrozenOrder:
    """The cards that follow, and what every page of the chain must agree on."""

    cards: tuple[RankedCard, ...]
    personalized: bool
    ranking_key: str


def _since(signals_since: datetime | None) -> str | None:
    return None if signals_since is None else signals_since.isoformat()


def encode(
    order: FrozenOrder, *, user_id: int, page_size: int, signals_since: datetime | None
) -> str:
    """`signals_since` is the value read before the signals were.

    The time of issue would not do: a reset can commit between reading the
    signals and signing the order made from them.
    """

    payload = {
        "v": VERSION,
        "account": user_id,
        "size": page_size,
        "since": _since(signals_since),
        "expires_at": int((timezone.now() + MAX_AGE).timestamp()),
        "key": order.ranking_key,
        "personalized": order.personalized,
        "ids": [card.story_id for card in order.cards],
        "reasons": "".join(_CODE_OF[card.reason, card.area] for card in order.cards),
    }
    return signing.dumps(payload, salt=_SALT, compress=True)


def _cards(ids: Sequence[int], reasons: str) -> tuple[RankedCard, ...]:
    return tuple(
        RankedCard(story_id, *_CODES[code]) for story_id, code in zip(ids, reasons, strict=True)
    )


def decode(
    token: str, *, user_id: int, page_size: int, signals_since: datetime | None
) -> FrozenOrder:
    try:
        payload = signing.loads(token, salt=_SALT)
    except signing.BadSignature:
        raise InvalidCursor from None
    # The signature proves that `encode` wrote the rest, so only its meaning is checked.
    if payload["v"] != VERSION:
        raise InvalidCursor
    expected = (user_id, page_size, _since(signals_since))
    if (payload["account"], payload["size"], payload["since"]) != expected:
        raise InvalidCursor
    if payload["expires_at"] <= int(timezone.now().timestamp()):
        raise InvalidCursor
    return FrozenOrder(
        cards=_cards(payload["ids"], payload["reasons"]),
        personalized=payload["personalized"],
        ranking_key=payload["key"],
    )
