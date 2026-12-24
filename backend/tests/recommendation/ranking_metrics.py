"""Score an order of Stories against corpus labels (#129).

This module measures; it never ranks. A `ranking` is a sequence of Story ids,
best first, and `areas` maps each Story to its labelled areas, primary first.
All figures look at the first `k` Stories, or at all of them when there are
fewer. Definitions:

- precision: the share of Stories with at least one area in `interests`.
- interest coverage: the share of `interests` that some Story has.
- area concentration: the largest share held by one primary area.
- exploration share: the share of Stories with no area in `interests`.
- recent share: the share of Stories published in the last `hours`.
- repeated-exposure rate: the share of Stories already shown in at least
  `sessions` For you sessions that the reader did not engage with.

An empty ranking scores 0.0 everywhere. Without interests, coverage is 1.0 and
precision has no meaning, so it raises.
"""

from collections import Counter
from collections.abc import Collection, Mapping, Sequence

Areas = Mapping[str, Sequence[str]]


def _share(hits: int, ranking: Sequence[str], k: int) -> float:
    shown = min(k, len(ranking))
    return hits / shown if shown else 0.0


def _top(ranking: Sequence[str], k: int) -> Sequence[str]:
    if k < 1:
        raise ValueError("k must be positive")
    if len(set(ranking)) != len(ranking):
        raise ValueError("a ranking lists each Story once")
    return ranking[:k]


def precision_at(ranking: Sequence[str], areas: Areas, interests: Collection[str], k=10) -> float:
    if not interests:
        raise ValueError("precision needs at least one interest")
    hits = sum(1 for story in _top(ranking, k) if set(areas[story]) & set(interests))
    return _share(hits, ranking, k)


def interest_coverage(
    ranking: Sequence[str], areas: Areas, interests: Collection[str], k=20
) -> float:
    if not interests:
        return 1.0
    shown = {area for story in _top(ranking, k) for area in areas[story]}
    return len(shown & set(interests)) / len(set(interests))


def area_concentration(ranking: Sequence[str], areas: Areas, k=20) -> float:
    counts = Counter(areas[story][0] for story in _top(ranking, k))
    return _share(max(counts.values(), default=0), ranking, k)


def exploration_share(
    ranking: Sequence[str], areas: Areas, interests: Collection[str], k=20
) -> float:
    hits = sum(1 for story in _top(ranking, k) if not set(areas[story]) & set(interests))
    return _share(hits, ranking, k)


def recent_share(
    ranking: Sequence[str], hours_ago: Mapping[str, float], k=20, hours: float = 24
) -> float:
    return _share(sum(1 for s in _top(ranking, k) if hours_ago[s] <= hours), ranking, k)


def repeated_exposure_rate(
    ranking: Sequence[str],
    exposures: Mapping[str, int],
    engaged: Collection[str],
    k=20,
    sessions=3,
) -> float:
    hits = sum(
        1
        for story in _top(ranking, k)
        if exposures.get(story, 0) >= sessions and story not in engaged
    )
    return _share(hits, ranking, k)
