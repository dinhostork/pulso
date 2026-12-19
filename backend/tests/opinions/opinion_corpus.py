"""Read and load the Opinion Engine evaluation corpus (#91).

The corpus (`tests/opinions/corpus/corpus.json`, catalogued in that
directory's README) is ground truth for grouping, labelling and counterpoints:
`group` says which Opinions of one Story and one position make the same
argument, `singleton` marks an Opinion that must stay unassigned, and
`counterpoint_group` says which argument groups under different positions
speak to the same point. It holds no vectors, similarities, thresholds or
engine output.

`read_corpus` parses and validates the file without a database.
`load_corpus` materializes it: one Story per corpus Story, one account per
corpus author, and every Opinion published through the Phase 4
`publish_opinion` service, so each one is `PUBLISHED` with an `ACTIVE`
Position. Stories have no write service, so they are created as News rows,
exactly as the Phase 4 test factories do.

Fixture ids are stable across runs; database primary keys are not, so tests
refer to Opinions through `LoadedCorpus.opinion_ids` and `LoadedCorpus.names`.
"""

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from uuid import UUID

from opinions.domain.lifecycle import PositionValue
from opinions.domain.text import InvalidDiscussionText, normalize_discussion_text

CORPUS_PATH = Path(__file__).resolve().parent / "corpus" / "corpus.json"

SINGLETON = "singleton"
POSITIONS = tuple(PositionValue)
CASES = ("small_group", "hard_negative", "multi_argument", "near_duplicate", "off_topic")
STORY_FIELDS = frozenset({"id", "title", "summary", "opinions"})
OPINION_FIELDS = frozenset({"id", "position", "group", "counterpoint_group", "cases", "body"})
MIN_GROUP_SIZE = 3
MAX_GROUP_SIZE = 8
SMALL_PARTITION = range(3, 6)
NOW = datetime(2026, 9, 19, 12, tzinfo=UTC)


class CorpusError(ValueError):
    """The corpus file breaks its documented schema."""


@dataclass(frozen=True)
class CorpusOpinion:
    id: str
    story: str
    position: PositionValue
    group: str
    counterpoint_group: str | None
    cases: tuple[str, ...]
    body: str

    @property
    def is_singleton(self) -> bool:
        return self.group == SINGLETON


@dataclass(frozen=True)
class CorpusStory:
    id: str
    title: str
    summary: str
    opinions: tuple[CorpusOpinion, ...]

    def partition(self, position: PositionValue) -> tuple[CorpusOpinion, ...]:
        return tuple(opinion for opinion in self.opinions if opinion.position == position)


@dataclass(frozen=True)
class Corpus:
    stories: tuple[CorpusStory, ...]

    @property
    def opinions(self) -> tuple[CorpusOpinion, ...]:
        return tuple(opinion for story in self.stories for opinion in story.opinions)

    def opinion(self, opinion_id: str) -> CorpusOpinion:
        for opinion in self.opinions:
            if opinion.id == opinion_id:
                return opinion
        raise KeyError(opinion_id)

    def groups(self) -> dict[str, tuple[CorpusOpinion, ...]]:
        """Argument group -> its Opinions, singletons excluded."""

        grouped = defaultdict(list)
        for opinion in self.opinions:
            if not opinion.is_singleton:
                grouped[opinion.group].append(opinion)
        return {group: tuple(members) for group, members in grouped.items()}

    def small_groups(self) -> tuple[str, ...]:
        """Groups of exactly 3 inside a partition of 3 to 5 Opinions."""

        found = []
        for story in self.stories:
            for position in POSITIONS:
                partition = story.partition(position)
                if len(partition) not in SMALL_PARTITION:
                    continue
                sizes = Counter(o.group for o in partition if not o.is_singleton)
                found.extend(group for group, size in sizes.items() if size == MIN_GROUP_SIZE)
        return tuple(sorted(found))

    def case_counts(self) -> dict[str, int]:
        """Opinion counts per catalogued case, for the README table."""

        counts = Counter(case for opinion in self.opinions for case in opinion.cases)
        groups = self.groups()
        return {
            "stories": len(self.stories),
            "opinions": len(self.opinions),
            "paraphrase_groups": len(groups),
            "grouped_opinions": sum(len(members) for members in groups.values()),
            "minority_groups": sum(1 for members in groups.values() if len(members) <= 4),
            "small_groups": len(self.small_groups()),
            "singletons": sum(1 for opinion in self.opinions if opinion.is_singleton),
            "counterpoint_groups": len(
                {o.counterpoint_group for o in self.opinions if o.counterpoint_group}
            ),
            **{case: counts[case] for case in CASES},
        }


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CorpusError(message)


def _opinion(record: object, story_id: str) -> CorpusOpinion:
    _require(isinstance(record, dict), f"{story_id}: an Opinion record is not an object")
    _require(set(record) == OPINION_FIELDS, f"{story_id}: Opinion fields {sorted(record)}")
    name = record["id"]
    _require(isinstance(name, str) and name, f"{story_id}: Opinion id must be text")
    _require(record["position"] in POSITIONS, f"{name}: unknown position")
    _require(isinstance(record["group"], str) and record["group"], f"{name}: group is required")
    counterpoint = record["counterpoint_group"]
    _require(
        counterpoint is None or (isinstance(counterpoint, str) and counterpoint),
        f"{name}: counterpoint_group must be text or null",
    )
    cases = record["cases"]
    _require(isinstance(cases, list), f"{name}: cases must be a list")
    _require(all(case in CASES for case in cases), f"{name}: unknown case in {cases}")
    _require(len(set(cases)) == len(cases), f"{name}: repeated case")
    body = record["body"]
    try:
        normalized = normalize_discussion_text(body)
    except InvalidDiscussionText as exc:
        raise CorpusError(f"{name}: {exc}") from None
    _require(normalized == body, f"{name}: body is not in its normalized form")
    return CorpusOpinion(
        id=name,
        story=story_id,
        position=PositionValue(record["position"]),
        group=record["group"],
        counterpoint_group=counterpoint,
        cases=tuple(cases),
        body=body,
    )


def _story(record: object) -> CorpusStory:
    _require(isinstance(record, dict), "a Story record is not an object")
    _require(set(record) == STORY_FIELDS, f"Story fields {sorted(record)}")
    name = record["id"]
    _require(isinstance(name, str) and name, "Story id must be text")
    for field in ("title", "summary"):
        _require(isinstance(record[field], str) and record[field].strip(), f"{name}: {field}")
    _require(isinstance(record["opinions"], list), f"{name}: opinions must be a list")
    opinions = tuple(_opinion(item, name) for item in record["opinions"])
    return CorpusStory(name, record["title"], record["summary"], opinions)


def _validate(corpus: Corpus) -> None:
    opinions = corpus.opinions
    names = Counter(opinion.id for opinion in opinions)
    _require(all(count == 1 for count in names.values()), "Opinion ids repeat")
    bodies = Counter(opinion.body for opinion in opinions)
    _require(all(count == 1 for count in bodies.values()), "Opinion bodies repeat")
    for group, members in corpus.groups().items():
        _require(
            len({(member.story, member.position) for member in members}) == 1,
            f"{group}: a group spans more than one partition",
        )
        _require(
            MIN_GROUP_SIZE <= len(members) <= MAX_GROUP_SIZE,
            f"{group}: groups hold {MIN_GROUP_SIZE}–{MAX_GROUP_SIZE} Opinions",
        )
        _require(
            len({member.counterpoint_group for member in members}) == 1,
            f"{group}: members disagree on counterpoint_group",
        )
    for opinion in opinions:
        if opinion.is_singleton or opinion.position == PositionValue.UNDECIDED:
            _require(
                opinion.counterpoint_group is None,
                f"{opinion.id}: only grouped SUPPORT, OPPOSE or PARTIAL Opinions have counterpoints",
            )
        if "off_topic" in opinion.cases:
            _require(opinion.is_singleton, f"{opinion.id}: off-topic Opinions stay unassigned")
        if {"multi_argument", "near_duplicate", "small_group"} & set(opinion.cases):
            _require(not opinion.is_singleton, f"{opinion.id}: labelled with a primary group")
    for story in corpus.stories:
        for position in POSITIONS:
            _require(bool(story.partition(position)), f"{story.id}: no {position} Opinions")


def read_corpus(path: Path = CORPUS_PATH) -> Corpus:
    document = json.loads(path.read_text(encoding="utf-8"))
    _require(document.get("schema_version") == 1, "unsupported schema_version")
    _require(document.get("language") == "en", "the corpus is English only")
    _require(set(document) == {"schema_version", "language", "stories"}, "top-level fields")
    corpus = Corpus(tuple(_story(record) for record in document["stories"]))
    _validate(corpus)
    return corpus


# --- loading into a test database -------------------------------------------------


@dataclass(frozen=True)
class LoadedCorpus:
    corpus: Corpus
    story_ids: Mapping[str, int]
    opinion_ids: Mapping[str, int]

    @property
    def names(self) -> Mapping[int, str]:
        """Database Opinion id -> corpus Opinion id."""

        return MappingProxyType({pk: name for name, pk in self.opinion_ids.items()})

    def labels(self):
        """Ground truth keyed by database Opinion id, for `tests.opinions.opinion_metrics`."""

        from tests.opinions.opinion_metrics import OpinionLabel

        return {
            self.opinion_ids[opinion.id]: OpinionLabel(
                partition=(opinion.story, opinion.position),
                group=None if opinion.is_singleton else opinion.group,
                counterpoint_group=opinion.counterpoint_group,
            )
            for opinion in self.corpus.opinions
        }


def _digest(*parts: str) -> str:
    return hashlib.sha256(":".join(parts).encode("utf-8")).hexdigest()


def _request_id(opinion_id: str) -> UUID:
    return UUID(_digest("opinion-corpus-request", opinion_id)[:32])


def _story_row(number: int, story: CorpusStory):
    from news.models import Article, RawArticle, Source, SourceEndpoint, Story, StoryArticle

    key = _digest("opinion-corpus-story", story.id)
    source = Source.objects.create(slug=f"opinion-corpus-{number}", name=f"Corpus source {number}")
    endpoint = SourceEndpoint.objects.create(
        source=source,
        kind=SourceEndpoint.Kind.RSS,
        url=f"https://opinion-corpus-{number}.example.org/rss",
    )
    raw = RawArticle.objects.create(
        endpoint=endpoint,
        external_key_kind=RawArticle.ExternalKeyKind.EXTERNAL_ID,
        external_key=story.id,
        external_id=story.id,
        url=f"https://opinion-corpus-{number}.example.org/{story.id}",
        payload={"title": story.title},
        payload_hash=key,
        fetched_at=NOW,
    )
    article = Article.objects.create(
        source=source,
        endpoint=endpoint,
        raw_article=raw,
        external_id=story.id,
        canonical_url=f"https://opinion-corpus-{number}.example.org/{story.id}",
        title=story.title,
        body_text=story.summary,
        language="en",
        content_fingerprint=key,
        first_seen_at=NOW,
    )
    row = Story.objects.create(language="en", status=Story.Status.ACTIVE)
    StoryArticle.objects.create(
        story=row, article=article, method=StoryArticle.Method.MANUAL, is_primary=True
    )
    return row


def _authors(count: int) -> list:
    from django.contrib.auth import get_user_model

    from accounts.application import set_display_name

    authors = []
    for number in range(1, count + 1):
        user = get_user_model().objects.create_user(username=f"corpus-author-{number:02d}")
        authors.append(set_display_name(user, f"Corpus reader {number:02d}")[0])
    return authors


def load_corpus(corpus: Corpus | None = None) -> LoadedCorpus:
    """Materialize the corpus through the Phase 4 participation service.

    Author N writes the Nth Opinion of every Story, so each account holds at
    most one Opinion per Story, as Phase 4 requires.
    """

    from opinions.application.participation import publish_opinion

    corpus = corpus or read_corpus()
    authors = _authors(max(len(story.opinions) for story in corpus.stories))
    story_ids, opinion_ids = {}, {}
    for number, story in enumerate(corpus.stories, start=1):
        row = _story_row(number, story)
        story_ids[story.id] = row.pk
        for author, opinion in zip(authors, story.opinions, strict=False):
            created, _ = publish_opinion(
                author_id=author.pk,
                story_id=row.pk,
                client_request_id=_request_id(opinion.id),
                value=opinion.position,
                body=opinion.body,
            )
            opinion_ids[opinion.id] = created.pk
    return LoadedCorpus(corpus, MappingProxyType(story_ids), MappingProxyType(opinion_ids))
