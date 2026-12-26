"""Rebuild what a reader could have been shown at each past choice (#139).

A situation is the first interaction of a reader with an article: the chosen
article, and the most recent articles that reader had not touched yet. Features
come from the code that serves readers (`affinities`, `build_entries`), over
signals strictly older than the choice.
"""

import hashlib
import os
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from multiprocessing import get_context

import numpy as np

from config import common
from recommendation.domain.affinity import KINDS, AffinityParameters, affinities
from recommendation.domain.profile_builder import StoryEntry, build_entries
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.signals import (
    STRONG_WEIGHT,
    Candidate,
    ReaderSignals,
    StorySignal,
    reading_weight,
)
from recommendation.training.deskdrop import COMMENT, VIEW, Deskdrop, Interaction

#: As many as For you ranks.
MAX_CANDIDATES = 300
DAY = 86400
#: Interactions from here on are only ever read for the report.
HELD_OUT_FROM = int(datetime(2016, 11, 1, tzinfo=UTC).timestamp())
HELD_OUT_BUCKETS = 3
#: The columns of `Situation.features`.
STRONG, READ, HOURS = range(3)


@dataclass(frozen=True, eq=False)
class Situation:
    reader_id: str
    at: int
    #: Whether the reader did more than view the article, then or later in this part of the data.
    demonstrated: bool
    #: One row for each candidate, newest first: strong affinity, read affinity, age in hours.
    features: np.ndarray
    #: The row of the chosen article.
    chosen: int


@dataclass(frozen=True)
class Replay:
    situations: tuple[Situation, ...]
    #: First interactions without an earlier signal, or whose article was not a candidate.
    skipped: int


def held_out_reader(reader_id: str) -> bool:
    digest = hashlib.sha256(f"split:{reader_id}".encode()).hexdigest()
    return int(digest, 16) % 10 < HELD_OUT_BUCKETS


def development_part(data: Deskdrop) -> Deskdrop:
    """What may choose weights: other readers, and only before the held-out time."""

    return replace(
        data,
        interactions=tuple(
            item
            for item in data.interactions
            if item.at < HELD_OUT_FROM and not held_out_reader(item.reader_id)
        ),
    )


def held_out_part(data: Deskdrop) -> Deskdrop:
    """The held-out readers with their whole history; replay it from `HELD_OUT_FROM`."""

    return replace(
        data,
        interactions=tuple(i for i in data.interactions if held_out_reader(i.reader_id)),
    )


def _signal(item: Interaction, story_id: int) -> StoryEntry:
    """What Pulso would have stored. The length of a view is unknown, so it is a plain open."""

    kind, weight = ProfileEntryKind.SAVED, STRONG_WEIGHT
    if item.event == COMMENT:
        kind = ProfileEntryKind.DISCUSSED
    elif item.event == VIEW:
        kind = ProfileEntryKind.READ
        weight = reading_weight(long_read=False, source_opened=False)
    return StoryEntry(kind, story_id, weight, datetime.fromtimestamp(item.at, UTC))


def _counts(item: Interaction, now: int) -> bool:
    days = (
        common.READING_EVENT_RETENTION_DAYS
        if item.event == VIEW
        else common.RECOMMENDATION_SIGNAL_WINDOW_DAYS
    )
    return now - days * DAY <= item.at < now


class _Replayer:
    def __init__(self, data: Deskdrop, vectors: np.ndarray, since: int):
        self.vectors, self.since = vectors, since
        self.shared = [article.shared_at for article in data.articles]
        self.place = {article.article_id: n for n, article in enumerate(data.articles)}
        # Story IDs start at 1, as in the database.
        self.candidates = [
            Candidate(n + 1, moment, moment, (1,), vectors[n])
            for n, moment in enumerate(datetime.fromtimestamp(at, UTC) for at in self.shared)
        ]

    def reader(self, interactions: Sequence[Interaction]) -> tuple[list[Situation], int]:
        """Every situation of one reader; `interactions` are in time order."""

        demonstrated = {item.article_id for item in interactions if item.event != VIEW}
        found, skipped, seen = [], 0, set()
        for item in interactions:
            if item.article_id in seen:
                continue
            seen.add(item.article_id)
            if item.at < self.since:
                continue
            situation = self._situation(item, interactions, item.article_id in demonstrated)
            if situation is None:
                skipped += 1
            else:
                found.append(situation)
        return found, skipped

    def _situation(self, choice, interactions, demonstrated) -> Situation | None:
        earlier = [item for item in interactions if item.at < choice.at]
        entries = build_entries(
            (),
            (_signal(i, self.place[i.article_id] + 1) for i in earlier if _counts(i, choice.at)),
        )
        if not entries.stories:
            return None
        touched = {self.place[item.article_id] for item in earlier}
        places = []
        for place in range(bisect_right(self.shared, choice.at) - 1, -1, -1):
            if place not in touched:
                places.append(place)
                if len(places) == MAX_CANDIDATES:
                    break
        chosen = self.place[choice.article_id]
        parameters = AffinityParameters()
        if chosen not in places or len(places) < parameters.min_centred_candidates:
            return None
        signals = tuple(
            StorySignal(
                entry.kind,
                entry.story_id,
                entry.base_weight,
                entry.evidence_at,
                self.vectors[entry.story_id - 1],
            )
            for entry in entries.stories
        )
        by_kind = affinities(
            [self.candidates[place] for place in places],
            ReaderSignals(stories=signals),
            None,
            now=datetime.fromtimestamp(choice.at, UTC),
            parameters=parameters,
        ).by_kind
        column = {kind: by_kind[:, n].clip(min=0) for n, kind in enumerate(KINDS)}
        features = np.stack(
            [
                column[ProfileEntryKind.SAVED] + column[ProfileEntryKind.DISCUSSED],
                column[ProfileEntryKind.READ],
                (choice.at - np.array([self.shared[place] for place in places])) / 3600,
            ],
            axis=1,
        )
        return Situation(choice.reader_id, choice.at, demonstrated, features, places.index(chosen))


_replayer: _Replayer | None = None


def _start(data: Deskdrop, vectors: np.ndarray, since: int) -> None:
    global _replayer
    _replayer = _Replayer(data, vectors, since)


def _replay_readers(readers: Iterable[Sequence[Interaction]]):
    assert _replayer is not None
    return [_replayer.reader(interactions) for interactions in readers]


@contextmanager
def _one_thread_each():
    """New processes read this when they load NumPy; without it they fight for the same cores."""

    names = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")
    before = {name: os.environ.get(name) for name in names}
    os.environ.update(dict.fromkeys(names, "1"))
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


def replay(
    data: Deskdrop, vectors: np.ndarray, *, since: int = 0, processes: int | None = None
) -> Replay:
    """The situations from `since` on, by time. The number of processes changes only the speed."""

    if len(vectors) != len(data.articles):
        raise ValueError("one vector for each article is needed")
    grouped: dict[str, list[Interaction]] = defaultdict(list)
    for item in data.interactions:
        grouped[item.reader_id].append(item)
    readers = [grouped[reader_id] for reader_id in sorted(grouped)]
    workers = min(8, os.cpu_count() or 1) if processes is None else processes
    results: Collection
    if workers == 1:
        _start(data, vectors, since)
        results = _replay_readers(readers)
    else:
        chunks = [readers[start::64] for start in range(64)]
        with (
            _one_thread_each(),
            ProcessPoolExecutor(
                workers,
                mp_context=get_context("spawn"),
                initializer=_start,
                initargs=(data, vectors, since),
            ) as pool,
        ):
            results = [item for chunk in pool.map(_replay_readers, chunks) for item in chunk]
    situations = [situation for found, _ in results for situation in found]
    situations.sort(key=lambda s: (s.at, s.reader_id, s.chosen))
    return Replay(tuple(situations), sum(skipped for _, skipped in results))
