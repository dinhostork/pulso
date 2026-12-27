"""The deterministic ranking rule and the fixed mix (#135, ADR-0020).

Pure functions: no account, clock, database or global random state. The rule
needs no training. It is the baseline the trained model is compared with and
the order used when the model cannot be. The model (#139) differs in the
`KindWeights` of the affinity score and in nothing else.

Each block of 20 has 12 affinity, 4 recent and 4 exploration places at fixed
positions. Every card gets the reason of the group it was taken from. A Story
that is not close enough to any signal takes no affinity place (#160); a recent
one does.
"""

import hashlib
import json
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import StrEnum

import numpy as np

from .affinity import KINDS, Affinities, AffinityParameters, affinities, decay
from .areas import InterestArea
from .profiles import ProfileEntryKind
from .signals import LONG_READ_WEIGHT, OPEN_WEIGHT, STRONG_WEIGHT, Candidate, ReaderSignals

RULE_VERSION = "rule-v1"
MODEL_VERSION = "model-v1"


class Reason(StrEnum):
    """The wire values of `for_you_v1`. Adding one is a breaking change."""

    INTEREST_AREA = "INTEREST_AREA"
    SIMILAR_TO_SAVED = "SIMILAR_TO_SAVED"
    SIMILAR_TO_DISCUSSED = "SIMILAR_TO_DISCUSSED"
    SIMILAR_TO_READ = "SIMILAR_TO_READ"
    RECENT = "RECENT"
    EXPLORATION = "EXPLORATION"


class Place(StrEnum):
    AFFINITY = "A"
    RECENT = "R"
    EXPLORATION = "E"


_KIND_REASONS = {
    ProfileEntryKind.AREA: Reason.INTEREST_AREA,
    ProfileEntryKind.SAVED: Reason.SIMILAR_TO_SAVED,
    ProfileEntryKind.DISCUSSED: Reason.SIMILAR_TO_DISCUSSED,
    ProfileEntryKind.READ: Reason.SIMILAR_TO_READ,
}
#: Where a place looks when its own group has nothing left. Every Story is in RECENT.
_FALLBACKS = {
    Place.AFFINITY: (Place.RECENT,),
    Place.RECENT: (),
    Place.EXPLORATION: (Place.AFFINITY, Place.RECENT),
}


@dataclass(frozen=True)
class RankingParameters:
    affinity: AffinityParameters = AffinityParameters()
    #: Below these similarities a signal neither scores nor explains a Story. A
    #: chosen area must also be the area nearest to the Story.
    min_area_similarity: float = 0.10
    min_story_similarity: float = 0.15
    recency_half_life_hours: float = 48
    #: The most a similar dismissed Story can take from a score.
    dismissal_penalty: float = 0.3
    repeated_sessions: int = 3
    #: Recency of a Story shown that often without engagement is multiplied by this.
    repeated_recency: float = 0.5
    block: str = "AARAE" * 4
    max_consecutive: int = 2
    #: At most this many cards of one nearest area in a block: 60%.
    max_area_cards: int = 12
    #: Each interest gets this many cards in a block, or fewer when there are many interests.
    min_interest_cards: int = 2


@dataclass(frozen=True)
class KindWeights:
    """How much the affinity to each kind of signal counts in the score.

    Everything at 1 is the rule. Strong signals are the unit of the model, so
    the hand-set influence of an area keeps its meaning.
    """

    area: float = 1.0
    strong: float = 1.0
    read: float = 1.0

    def by_kind(self) -> np.ndarray:
        """One weight for each column of `Affinities.by_kind`."""

        weights = {ProfileEntryKind.AREA: self.area, ProfileEntryKind.READ: self.read}
        return np.array([weights.get(kind, self.strong) for kind in KINDS])


RULE_WEIGHTS = KindWeights()


@dataclass(frozen=True)
class RankedCard:
    story_id: int
    #: None only when the page is not personalized.
    reason: Reason | None = None
    #: The chosen area behind INTEREST_AREA; never a label of the Story.
    area: InterestArea | None = None


@dataclass(frozen=True)
class Ranking:
    cards: tuple[RankedCard, ...]
    #: False when no signal could be used: the order is then exactly Latest.
    personalized: bool
    #: Cards taken from each group, and places another group had to fill. Safe to log.
    filled: Mapping[Place, int] = field(default_factory=dict)
    shortfalls: Mapping[Place, int] = field(default_factory=dict)


def ranking_key(
    parameters: RankingParameters, areas_key: str | None, weights: KindWeights | None = None
) -> str:
    """Identifies every parameter, the area vectors and the model's weights behind an order.

    Without `weights` the order is the rule's.
    """

    content = [asdict(parameters), [STRONG_WEIGHT, LONG_READ_WEIGHT, OPEN_WEIGHT], areas_key]
    if weights is not None:
        content.append(asdict(weights))
    digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]
    return f"{RULE_VERSION if weights is None else MODEL_VERSION}:{digest}"


def matching(found: Affinities, parameters: RankingParameters) -> np.ndarray:
    """`by_kind` with a zero wherever the signal is too far to be a reason for the Story."""

    area = KINDS.index(ProfileEntryKind.AREA)
    close = found.closest >= parameters.min_story_similarity
    close[:, area] = (found.closest[:, area] >= parameters.min_area_similarity) & np.array(
        [
            chosen is not None and chosen is nearest
            for chosen, nearest in zip(found.chosen_area, found.nearest_area, strict=True)
        ],
        dtype=bool,
    )
    return np.where(close, np.clip(found.by_kind, 0, None), 0)


def affinity_scores(
    found: Affinities, parameters: RankingParameters, weights: KindWeights = RULE_WEIGHTS
) -> np.ndarray:
    """The weighted sum of the affinities that match, less a penalty near dismissed Stories.

    Two kinds that agree count more than one. A negative affinity to one kind
    never cancels another: a reader may have unrelated interests.
    """

    return matching(found, parameters) @ weights.by_kind() - penalties(found, parameters)


def penalties(found: Affinities, parameters: RankingParameters) -> np.ndarray:
    return parameters.dismissal_penalty * found.dismissed


class _Mix:
    """Fills places one by one, keeping the diversity limits while there is an alternative."""

    def __init__(self, candidates, found: Affinities, groups, parameters: RankingParameters):
        self.candidates, self.found, self.groups = candidates, found, groups
        self.parameters = parameters
        self.used: set[int] = set()
        self.order: list[tuple[int, Place]] = []
        interests = len(found.interests)
        places = parameters.block.count(Place.AFFINITY)
        self.floor = min(parameters.min_interest_cards, places // interests) if interests else 0

    def _start_place(self) -> None:
        size, done = len(self.parameters.block), len(self.order)
        self.position = done % size
        block = [index for index, _ in self.order[done - self.position :]]
        self.areas = Counter(self.found.nearest_area[index] for index in block)
        last = [index for index, _ in self.order[-self.parameters.max_consecutive :]]
        self.blocked_area = self.blocked_source = None
        if len(last) == self.parameters.max_consecutive:
            areas = {self.found.nearest_area[index] for index in last}
            sources = {self.candidates[index].source_ids for index in last}
            if len(areas) == 1:
                self.blocked_area = areas.pop()
            if len(sources) == 1 and len(single := sources.pop()) == 1:
                self.blocked_source = single

    def _within_share(self, index: int) -> bool:
        area = self.found.nearest_area[index]
        return area is None or self.areas[area] < self.parameters.max_area_cards

    def _varied(self, index: int) -> bool:
        area = self.found.nearest_area[index]
        return (area is None or area != self.blocked_area) and (
            self.blocked_source is None or self.candidates[index].source_ids != self.blocked_source
        )

    def _first(self, group: Place, *checks) -> int | None:
        return next(
            (
                index
                for index in self.groups[group]
                if index not in self.used and all(check(index) for check in checks)
            ),
            None,
        )

    def _owed_interest(self) -> int | None:
        """A card of an interest that would otherwise miss its minimum in this block."""

        owed = {
            area: missing
            for area in self.found.interests
            if (missing := self.floor - self.areas[area]) > 0
        }
        places_left = self.parameters.block[self.position :].count(Place.AFFINITY)
        if not owed or places_left > sum(owed.values()):
            return None
        return self._first(
            Place.AFFINITY,
            lambda index: self.found.nearest_area[index] in owed,
            self._within_share,
            self._varied,
        )

    def _choose(self, place: Place) -> tuple[int, Place]:
        if place is Place.AFFINITY and (owed := self._owed_interest()) is not None:
            return owed, place
        groups = (place, *_FALLBACKS[place])
        # The area share outranks the mix, and the mix outranks consecutive cards.
        for options in (groups[:1], groups[1:]):
            for checks in ((self._within_share, self._varied), (self._within_share,)):
                for group in options:
                    if (index := self._first(group, *checks)) is not None:
                        return index, group
        for group in groups:
            if (index := self._first(group)) is not None:
                return index, group
        raise AssertionError("every candidate is in the recent group")

    def fill(self, count: int) -> tuple[list[tuple[int, Place]], Counter]:
        shortfalls: Counter = Counter()
        while len(self.order) < count:
            self._start_place()
            place = Place(self.parameters.block[self.position])
            index, group = self._choose(place)
            if group is not place:
                shortfalls[place] += 1
            self.used.add(index)
            self.order.append((index, group))
        return self.order, shortfalls


def _exploration(found: Affinities, reader: ReaderSignals, repeated, seed) -> list[int]:
    """Stories outside the chosen areas, in the half farthest from every signal, shuffled."""

    known = np.flatnonzero(found.has_vector)
    middle = np.median(found.closeness[known])
    pool = [
        int(index)
        for index in known
        if found.closeness[index] < middle
        and found.nearest_area[index] not in reader.areas
        and not repeated[index]
    ]
    random.Random(seed).shuffle(pool)
    return pool


def _card(
    candidate: Candidate, group: Place, matched: np.ndarray, area: InterestArea | None
) -> RankedCard:
    """`matched` is the Story's weighted affinity to each kind, `area` its closest chosen area."""

    if group is Place.RECENT:
        return RankedCard(candidate.story_id, Reason.RECENT)
    if group is Place.EXPLORATION:
        return RankedCard(candidate.story_id, Reason.EXPLORATION)
    kind = KINDS[int(matched.argmax())]
    return RankedCard(
        candidate.story_id, _KIND_REASONS[kind], area if kind is ProfileEntryKind.AREA else None
    )


def affinity_order(scores: np.ndarray, repeated: np.ndarray) -> list[int]:
    """Candidates by score, best first; ties keep Latest order. Only a match takes part."""

    order = np.argsort(-scores, kind="stable")
    return [int(index) for index in order if scores[index] > 0 and not repeated[index]]


def rank(
    candidates: Sequence[Candidate],
    reader: ReaderSignals,
    *,
    areas: np.ndarray | None,
    now: datetime,
    seed: int | str,
    limit: int = 200,
    parameters: RankingParameters = RankingParameters(),
    weights: KindWeights = RULE_WEIGHTS,
) -> Ranking:
    """Order up to `limit` candidates for one reader.

    `areas` holds the reference vectors, or None when there are none for the
    model. `seed` changes only which Stories fill the exploration places. The
    order of the inputs never changes the result. `weights` are the rule's or the
    model's; they change the order of the affinity cards, never the mix.
    """

    pool = sorted(candidates, key=lambda item: (item.created_at, item.story_id), reverse=True)
    found = affinities(pool, reader, areas, now=now, parameters=parameters.affinity)
    hidden = {item.story_id for item in reader.dismissals}
    shown = [index for index, item in enumerate(pool) if item.story_id not in hidden]
    if not found.usable:
        return Ranking(tuple(RankedCard(pool[i].story_id) for i in shown[:limit]), False)

    engaged = {item.story_id for item in reader.stories if item.weight >= LONG_READ_WEIGHT}
    repeated = np.array(
        [
            reader.exposures.get(item.story_id, 0) >= parameters.repeated_sessions
            and item.story_id not in engaged
            for item in pool
        ],
        dtype=bool,
    )
    hours = np.array([(now - item.published_at).total_seconds() / 3600 for item in pool])
    recency = decay(hours, parameters.recency_half_life_hours)
    recency = np.where(repeated, recency * parameters.repeated_recency, recency)
    groups = {
        Place.AFFINITY: affinity_order(affinity_scores(found, parameters, weights), repeated),
        Place.RECENT: [
            int(i) for i in np.argsort(-(recency - penalties(found, parameters)), kind="stable")
        ],
        Place.EXPLORATION: _exploration(found, reader, repeated, seed),
    }
    visible = set(shown)
    groups = {place: [i for i in order if i in visible] for place, order in groups.items()}
    order, shortfalls = _Mix(pool, found, groups, parameters).fill(min(limit, len(shown)))
    matched = matching(found, parameters) * weights.by_kind()
    return Ranking(
        cards=tuple(
            _card(pool[index], group, matched[index], found.chosen_area[index])
            for index, group in order
        ),
        personalized=True,
        filled=dict(Counter(group for _, group in order)),
        shortfalls=dict(shortfalls),
    )
