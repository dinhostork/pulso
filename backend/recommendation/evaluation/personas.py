"""Turn a corpus persona into the signals the ranking functions receive.

The vectors were recorded from the pinned local model, one for each corpus
Story, so nothing here needs a model or a network. `corpus/README.md` says how
to record them again.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path

from recommendation.domain.areas import InterestArea
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.signals import (
    STRONG_WEIGHT,
    Dismissal,
    ReaderSignals,
    StorySignal,
    reading_weight,
)
from recommendation.evaluation.ranking_corpus import Persona, RankingCorpus, Signal
from semantic.vectors import decode_vector

RECORDING_PATH = Path(__file__).resolve().parent / "corpus" / "recorded_local_embeddings.json"


@cache
def _recording() -> dict:
    return json.loads(RECORDING_PATH.read_text(encoding="utf-8"))


def recorded_model_key() -> str:
    return _recording()["model_key"]


def corpus_vectors(corpus: RankingCorpus) -> dict[str, Sequence[float]]:
    """Story id -> its recorded vector. A text that was not recorded fails."""

    vectors = _recording()["vectors"]
    return {
        story.id: decode_vector(
            vectors[hashlib.sha256(story.embedding_input.encode("utf-8")).hexdigest()]
        )
        for story in corpus.stories.values()
    }


def _weight(signal: Signal) -> float:
    if signal.kind != "READ":
        return STRONG_WEIGHT
    return reading_weight(
        long_read=signal.evidence == "READ_LONG",
        source_opened=signal.evidence == "SOURCE_OPENED",
    )


def reader_signals(
    persona: Persona,
    vectors: Mapping[str, Sequence[float]],
    *,
    story_ids: Mapping[str, int],
    now: datetime,
) -> ReaderSignals:
    """What the persona did, dated back from `now`. `story_ids` numbers the corpus Stories."""

    return ReaderSignals(
        areas=tuple(InterestArea(area) for area in persona.areas),
        stories=tuple(
            StorySignal(
                kind=ProfileEntryKind(signal.kind),
                story_id=story_ids[signal.story],
                weight=_weight(signal),
                evidence_at=now - timedelta(days=signal.days_ago),
                vector=vectors[signal.story],
            )
            for signal in persona.signals
        ),
        dismissals=tuple(Dismissal(story_ids[item], vectors[item]) for item in persona.dismissed),
        exposures={story_ids[item]: count for item, count in persona.exposures.items()},
    )
