"""Read the synthetic ranking corpus (#129).

The corpus (`tests/recommendation/corpus/corpus.json`, catalogued in that
directory's README) is ground truth for ranking: `areas` says what each
fictional Story is about, and `interests` which areas each persona should find
relevant. It holds no vectors, similarities, weights or ranker output.

`CANDIDATE` Stories are the ones a ranker orders. `HISTORY` Stories are older
and exist to be signals, so a persona's saves and reads do not match themselves.
"""

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from news.domain.embeddings import article_embedding_input

CORPUS_PATH = Path(__file__).resolve().parent / "corpus" / "corpus.json"
_CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "recommendation"

AREAS = tuple(json.loads((_CONTRACTS / "preferences-default.json").read_text())["available_areas"])
SETS = ("HISTORY", "CANDIDATE")
CASES = ("same_entity", "border_area", "near_duplicate", "misleading_words")
SPLITS = ("CALIBRATION", "HELD_OUT")
PERSONA_KINDS = (
    "one_interest",
    "two_interests",
    "three_interests",
    "areas_only",
    "no_signals",
    "heavy_dismisser",
)
SIGNAL_KINDS = ("SAVED", "DISCUSSED", "READ")
READ_EVIDENCE = ("OPENED", "READ_LONG", "SOURCE_OPENED")
SIGNAL_DAYS = {"SAVED": 90, "DISCUSSED": 90, "READ": 30}
MAX_INPUT_CHARS = 2000

STORY_FIELDS = frozenset(
    {"id", "set", "title", "summary", "areas", "source", "published_hours_ago", "cases"}
)
OPTIONAL_STORY_FIELDS = frozenset({"entity", "topic"})
PERSONA_FIELDS = frozenset(
    {"id", "split", "kind", "interests", "areas", "signals", "dismissed", "exposures"}
)


class CorpusError(ValueError):
    """The corpus file breaks its documented schema."""


@dataclass(frozen=True)
class RankingStory:
    id: str
    set: str
    title: str
    summary: str
    areas: tuple[str, ...]  # the first one is the primary area
    source: str
    published_hours_ago: float
    cases: tuple[str, ...]
    entity: str | None = None
    topic: str | None = None

    @property
    def embedding_input(self) -> str:
        """The text News embeds for a Story with this single Article."""

        return article_embedding_input(
            title=self.title, description="", body_text=self.summary, max_chars=MAX_INPUT_CHARS
        )


@dataclass(frozen=True)
class Signal:
    kind: str
    story: str
    days_ago: float
    evidence: str | None = None


@dataclass(frozen=True)
class Persona:
    id: str
    split: str
    kind: str
    interests: tuple[str, ...]  # ground truth, never given to a ranker
    areas: tuple[str, ...]  # chosen in the app
    signals: tuple[Signal, ...]
    dismissed: tuple[str, ...]
    exposures: Mapping[str, int]  # Story -> For you sessions in which it was shown

    @property
    def signal_stories(self) -> frozenset[str]:
        return frozenset(signal.story for signal in self.signals)


@dataclass(frozen=True)
class RankingCorpus:
    stories: Mapping[str, RankingStory]
    personas: tuple[Persona, ...]

    @property
    def candidates(self) -> tuple[RankingStory, ...]:
        return tuple(story for story in self.stories.values() if story.set == "CANDIDATE")

    @property
    def story_areas(self) -> dict[str, tuple[str, ...]]:
        return {story.id: story.areas for story in self.stories.values()}

    def split(self, name: str) -> tuple[Persona, ...]:
        return tuple(persona for persona in self.personas if persona.split == name)

    def persona(self, persona_id: str) -> Persona:
        return next(persona for persona in self.personas if persona.id == persona_id)

    def case_counts(self) -> dict[str, int]:
        """Counts for the README table."""

        cases = Counter(case for story in self.stories.values() for case in story.cases)
        return {
            "stories": len(self.stories),
            "candidates": len(self.candidates),
            "history": len(self.stories) - len(self.candidates),
            **{case: cases[case] for case in CASES},
            "personas": len(self.personas),
            "held_out": len(self.split("HELD_OUT")),
        }


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CorpusError(message)


def _subset(values: object, allowed: tuple[str, ...], where: str) -> tuple[str, ...]:
    _require(isinstance(values, list), f"{where} is not a list")
    _require(len(values) == len(set(values)), f"{where} repeats a value")
    _require(set(values) <= set(allowed), f"{where} has an unknown value")
    return tuple(values)


def _story(record: dict) -> RankingStory:
    where = f"Story {record.get('id')!r}"
    keys = set(record)
    _require(STORY_FIELDS <= keys, f"{where} misses a field")
    _require(keys <= STORY_FIELDS | OPTIONAL_STORY_FIELDS, f"{where} has an unknown field")
    for name in ("id", "title", "summary", "source"):
        text = record[name]
        _require(isinstance(text, str) and text == " ".join(text.split()) != "", f"{where} {name}")
    _require(record["set"] in SETS, f"{where} has an unknown set")
    _require(record["published_hours_ago"] > 0, f"{where} is not in the past")
    areas = _subset(record["areas"], AREAS, f"{where} areas")
    cases = _subset(record["cases"], CASES, f"{where} cases")
    _require(1 <= len(areas) <= 2, f"{where} needs one or two areas")
    _require((len(areas) == 2) == ("border_area" in cases), f"{where} areas and case differ")
    _require(("entity" in record) == ("same_entity" in cases), f"{where} entity and case differ")
    _require(("topic" in record) == ("near_duplicate" in cases), f"{where} topic and case differ")
    return RankingStory(**{**record, "areas": areas, "cases": cases})


def _signal(record: dict, stories: Mapping[str, RankingStory], where: str) -> Signal:
    _require({"kind", "story", "days_ago"} <= set(record), f"{where}: a signal misses a field")
    _require(set(record) <= {"kind", "story", "days_ago", "evidence"}, f"{where}: unknown field")
    signal = Signal(**record)
    _require(signal.kind in SIGNAL_KINDS, f"{where}: unknown signal kind")
    _require(signal.story in stories, f"{where}: unknown Story {signal.story!r}")
    _require(
        signal.evidence in READ_EVIDENCE if signal.kind == "READ" else signal.evidence is None,
        f"{where}: evidence belongs to reads only",
    )
    age = stories[signal.story].published_hours_ago / 24
    _require(0 <= signal.days_ago <= min(age, SIGNAL_DAYS[signal.kind]), f"{where}: signal time")
    return signal


def _persona(record: dict, stories: Mapping[str, RankingStory]) -> Persona:
    where = f"Persona {record.get('id')!r}"
    _require(set(record) == PERSONA_FIELDS, f"{where} has missing or unknown fields")
    _require(record["split"] in SPLITS, f"{where} has an unknown split")
    _require(record["kind"] in PERSONA_KINDS, f"{where} has an unknown kind")
    signals = tuple(_signal(signal, stories, where) for signal in record["signals"])
    pairs = [(signal.kind, signal.story) for signal in signals]
    _require(len(pairs) == len(set(pairs)), f"{where} repeats a signal")
    candidates = tuple(story.id for story in stories.values() if story.set == "CANDIDATE")
    exposures = record["exposures"]
    _subset(list(exposures), candidates, f"{where} exposures")
    _require(all(type(n) is int and n > 0 for n in exposures.values()), f"{where} exposures")
    return Persona(
        id=record["id"],
        split=record["split"],
        kind=record["kind"],
        interests=_subset(record["interests"], AREAS, f"{where} interests"),
        areas=_subset(record["areas"], AREAS, f"{where} areas"),
        signals=signals,
        dismissed=_subset(record["dismissed"], candidates, f"{where} dismissed"),
        exposures=MappingProxyType(dict(exposures)),
    )


def read_corpus(path: Path = CORPUS_PATH) -> RankingCorpus:
    document = json.loads(path.read_text(encoding="utf-8"))
    _require(
        set(document) == {"schema_version", "language", "stories", "personas"}, "unknown fields"
    )
    _require(document["schema_version"] == 1 and document["language"] == "en", "unknown schema")
    records = [_story(record) for record in document["stories"]]
    stories = {story.id: story for story in records}
    _require(len(stories) == len(records), "a Story id is repeated")
    texts = {story.embedding_input for story in records}
    _require(len(texts) == len(records), "a Story text is repeated")
    personas = tuple(_persona(record, stories) for record in document["personas"])
    _require(len({persona.id for persona in personas}) == len(personas), "a Persona id is repeated")
    return RankingCorpus(stories=MappingProxyType(stories), personas=personas)
