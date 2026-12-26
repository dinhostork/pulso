"""Phase 6 acceptance loop (#142): notice, areas, signals, profile, For you, controls, erasure.

Two accounts read the synthetic ranking corpus over authenticated HTTP. The
profile sweep runs as its Celery task body, with vectors recorded from the
pinned local model, the real area vectors and the real ranking model.
`test_profile_celery_smoke.py` covers the broker and a separate worker.

`recommendation-loop.json` in the contract fixtures is this module's output; the
mobile integration suite decodes and renders it. Set
`PULSO_WRITE_RECOMMENDATION_LOOP_FIXTURE=1` to rewrite it after an intended change.
"""

import json
import logging
import os
import re
import runpy
import uuid
from datetime import UTC, datetime, timedelta
from io import StringIO
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from news.application import ranking_reads
from news.models import Source, Story, StoryArticle, StoryEmbedding, StorySynthesisElement
from opinions.models import Opinion, Position
from reading.models import Bookmark, FeedImpression, ReadingEvent
from recommendation import tasks
from recommendation.application import for_you
from recommendation.domain.areas import InterestArea
from recommendation.evaluation.personas import corpus_vectors, recorded_model_key
from recommendation.evaluation.ranking_corpus import read_corpus
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    StoryDismissal,
)
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.news.story_read_builders import make_article, make_published_story

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
FOR_YOU = "/api/feed/for-you"
PREFERENCES = "/api/recommendation/preferences"
CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "recommendation"
FIXTURE = CONTRACTS / "recommendation-loop.json"
CHECK = runpy.run_path(str(CONTRACTS / "check.py"))
#: Fixed, so that exploration picks the same Stories in every run, and long enough
#: to be told apart from a count in a log line.
FIRST_STORY_ID = 7_000_001
FIRST_ACCOUNT_ID = 8_000_001
OPINION_BODY = "The trial should publish its results before the next season."
PRIVATE_KEY = re.compile(r"(^|_)(user|account|story|area|score|weight|affinity|cursor)(_id)?$")
RECOMMENDATION_MODELS = tuple(apps.get_app_config("recommendation").get_models())
DERIVED = (InterestProfile, StoryDismissal, ReadingEvent, FeedImpression, InterestSelection)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr("django.utils.timezone.now", lambda: state["now"])
    # Signatures carry a timestamp of their own; only that module's clock is replaced.
    signing_clock = SimpleNamespace(time=lambda: state["now"].timestamp())
    monkeypatch.setattr("django.core.signing.time", signing_clock)
    monkeypatch.setattr(for_you.secrets, "token_hex", lambda _: "seed")
    monkeypatch.setattr(ranking_reads, "configured_provider", lambda: LocalEmbeddingProvider)
    cache.clear()  # The write throttles.
    yield state
    cache.clear()


@pytest.fixture
def stories():
    """Corpus name -> the published Story, with its own text, age, source and vector."""

    with connection.cursor() as cursor:
        cursor.execute(f"ALTER SEQUENCE news_story_id_seq RESTART WITH {FIRST_STORY_ID}")
    corpus, sources, published = read_corpus(), {}, {}
    vectors = corpus_vectors(corpus)
    for item in corpus.stories.values():
        if item.source not in sources:
            sources[item.source] = Source.objects.create(slug=item.source, name=item.source)
        story, synthesis = make_published_story(
            make_article(source=sources[item.source], title=item.title), title=item.title
        )
        StorySynthesisElement.objects.filter(
            synthesis=synthesis, kind=StorySynthesisElement.Kind.SUMMARY
        ).update(text=item.summary)
        at = NOW - timedelta(hours=item.published_hours_ago)
        Story.objects.filter(pk=story.pk).update(
            created_at=at, first_published_at=at, last_published_at=at
        )
        synthesis.generated_at = at + timedelta(seconds=30)
        synthesis.save(update_fields=["generated_at"])
        vector = [float(value) for value in vectors[item.id]]
        StoryEmbedding.objects.create(
            story=story,
            model_key=recorded_model_key(),
            dimension=len(vector),
            vector=vector,
            member_count=1,
        )
        published[item.id] = story
    return published


class Reader:
    """One account that uses the product over HTTP only."""

    numbers = count(FIRST_ACCOUNT_ID)

    def __init__(self, name):
        self.user = get_user_model().objects.create_user(
            id=next(self.numbers), username=name, display_name=name.title()
        )
        self.client = APIClient()
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}")

    def call(self, method, path, body=None, *, status=200):
        options = {} if method == "get" else {"format": "json"}
        response = getattr(self.client, method)(path, body, **options)
        assert response.status_code == status, response.content
        assert response["Cache-Control"] == "private, no-store"
        return response.json() if response.content else None

    def refused(self, code, *, status=409, **query):
        assert self.call("get", FOR_YOU, query, status=status)["code"] == code

    def not_collected(self, code, *events):
        body = {"events": list(events)}
        assert self.call("post", "/api/reading-events", body, status=409)["code"] == code

    def page(self, limit=20, **query):
        page = self.call("get", FOR_YOU, {"limit": limit, **query})
        CHECK["validate"](page)
        CHECK["check_page"](page)
        return page

    def chain(self, limit=50):
        pages = [self.page(limit)]
        while cursor := pages[-1]["next_cursor"]:
            pages.append(self.page(limit, cursor=cursor))
        return [card for page in pages for card in page["results"]]

    def latest(self):
        cards, cursor = [], None
        while cursor or not cards:
            query = {"limit": 50} | ({"cursor": cursor} if cursor else {})
            page = self.call("get", "/api/feed", query)
            cards, cursor = cards + page["results"], page["next_cursor"]
        return cards

    def update(self, **body):
        preferences = self.call("patch", PREFERENCES, body)
        CHECK["check_preferences"](preferences)
        return preferences

    def report(self, *events):
        """Reading events; returns the outcome and code of each."""

        body = {"events": list(events)}
        results = self.call("post", "/api/reading-events", body)["results"]
        return [(item["outcome"], item["code"]) for item in results]

    def rows(self):
        """How many rows this account has in every table that feeds or stores Recommendation."""

        counted = {
            model.__name__: model.objects.filter(user=self.user).count()
            for model in (*RECOMMENDATION_MODELS, ReadingEvent, FeedImpression, Bookmark, Position)
            if model is not InterestProfileEntry
        }
        return {name: number for name, number in counted.items() if number}


def event(story, kind="STORY_OPENED", **changes):
    return {
        "event_id": str(uuid.uuid4()),
        "kind": kind,
        "story_id": str(story.pk),
        "reading_session_id": str(uuid.uuid4()),
        "duration_bucket": "OVER_120S" if kind == "STORY_READ" else None,
        "article_id": None,
        "policy_version": 1,
        "occurred_at": "2026-12-26T11:59:00Z",
        **changes,
    }


def impression(story_id, position):
    return {
        "event_id": str(uuid.uuid4()),
        "story_id": story_id,
        "feed_session_id": str(uuid.uuid4()),
        "position": position,
        "surface": "FOR_YOU_FEED",
        "policy_version": 1,
        "occurred_at": "2026-12-26T11:59:00Z",
    }


def ids(cards):
    return [card["id"] for card in cards]


def plain(cards):
    """Cards as Latest carries them."""

    return [{key: card[key] for key in card if key != "recommendation"} for card in cards]


def sweep():
    result = tasks.rebuild_profiles.run()
    assert result["failed"] == result["overdue"] == 0
    return result.get("rebuilt", 0)


def integrity():
    """Every count of the audit is 0, the informative ones too."""

    out = StringIO()
    call_command("recommendation_integrity", stdout=out)  # Raises on any error count.
    counts = [line.split("=") for line in out.getvalue().splitlines()]
    assert counts and not [name for name, number in counts if number != "0"]


@pytest.fixture
def log():
    """Everything any logger emits, with every attribute a formatter could reach."""

    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            extra = {key: str(value) for key, value in vars(record).items()}
            lines.append({**extra, "message": record.getMessage()})

    handler = Keep(level=logging.DEBUG)
    loggers = [logging.getLogger(name) for name in ("", "pulso")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
    yield lines
    for logger, level in zip(loggers, levels, strict=True):
        logger.removeHandler(handler)
        logger.setLevel(level)


# The loop --------------------------------------------------------------------


def test_the_whole_loop(stories, log, clock):
    ana, bruno = Reader("ana-reader"), Reader("bruno-reader")
    saved = stories["phone-battery-solid"]
    discussed = stories["quantum-error"]
    read = stories["satellite-internet-village"]
    cursors = []

    # Before the notice: nothing personal is served or collected.
    ana.refused("notice_required")
    ana.not_collected("notice_required", event(read))
    assert ana.rows() == {}

    # One reader chooses areas, the other skips them and gets Latest.
    assert ana.update(notice_version=1, areas=["TECHNOLOGY", "HEALTH"])["notice_seen"]
    assert bruno.update(notice_version=1)["areas"] == []
    latest = bruno.latest()
    assert len(latest) == len(stories)
    unsigned = bruno.chain()
    assert plain(unsigned) == latest
    assert all(card["recommendation"] is None for card in unsigned)
    assert {card["recommendation"]["area"] for card in ana.chain()} == {
        None,
        "TECHNOLOGY",
        "HEALTH",
    }

    # Signals, all through the product.
    source = StoryArticle.objects.get(story=read).article_id
    events = [
        event(read),
        event(read, "STORY_READ"),
        event(read, "SOURCE_OPENED", article_id=str(source)),
    ]
    assert ana.report(*events) == [("accepted", None)] * 3
    assert ana.report(*events) == [("duplicate", None)] * 3
    ana.call("put", f"/api/bookmarks/{saved.pk}")
    opinion = ana.call(
        "post",
        f"/api/stories/{discussed.pk}/opinions",
        {"client_request_id": str(uuid.uuid4()), "position": "SUPPORT", "body": OPINION_BODY},
        status=201,
    )

    # The sweep stores what a request had computed for itself.
    computed = ana.chain()
    assert sweep() == 2
    assert ana.chain() == computed
    entries = InterestProfileEntry.objects.filter(profile__user=ana.user)
    assert {(entry.kind, entry.story_id or entry.area) for entry in entries} == {
        ("AREA", "TECHNOLOGY"),
        ("AREA", "HEALTH"),
        ("SAVED", saved.pk),
        ("DISCUSSED", discussed.pk),
        ("READ", read.pk),
    }
    assert {card["recommendation"]["reason"] for card in computed} >= {
        "INTEREST_AREA",
        "SIMILAR_TO_SAVED",
        "RECENT",
        "EXPLORATION",
    }

    # Another order for each account, and the same Story for everyone.
    assert sorted(ids(computed)) == sorted(ids(latest)) and ids(computed) != ids(latest)
    CHECK["check_same_facts"]([{"results": cards} for cards in (computed, unsigned, latest)])
    assert [card["id"] for card in computed if card["viewer"]["bookmarked"]] == [str(saved.pk)]
    assert not any(card["viewer"]["bookmarked"] for card in unsigned)
    detail = ana.call("get", f"/api/stories/{computed[0]['id']}")
    assert detail["title"] == computed[0]["title"] and "recommendation" not in detail

    # What the reader thinks never matters, only that they joined.
    for revision, position in enumerate(("OPPOSE", "PARTIAL", "UNDECIDED"), start=1):
        ana.call(
            "patch",
            f"/api/opinions/{opinion['id']}",
            {"expected_revision": revision, "position": position, "body": OPINION_BODY},
        )
        assert ana.chain() == computed
        sweep()
        assert ana.chain() == computed

    # "Not interested" hides one Story at once and Undo brings the same order back.
    first = computed[0]["id"]
    dismissal = f"/api/recommendation/dismissals/{first}"
    assert ana.call("put", dismissal)["dismissed"]
    assert sorted(ids(ana.chain())) == sorted(set(ids(computed)) - {first})
    assert first in ids(ana.latest()) and first in ids(bruno.chain())
    ana.call("delete", dismissal, status=204)
    assert ana.chain() == computed

    # Shown three times without an answer: later in the order, still there.
    shown = [impression(first, 0) for _ in range(3)]
    ana.call("post", "/api/feed-impressions", {"events": shown})
    exposed = ana.chain()
    assert ids(exposed).index(first) > 0 and sorted(ids(exposed)) == sorted(ids(computed))

    # Pause stops the order, also for pages already begun, and the collection. It keeps the rest.
    before = ana.page(5)
    cursors.append(before["next_cursor"])
    kept = ana.rows()
    clock["now"] += timedelta(minutes=1)
    assert ana.update(state="PAUSED")["areas"] == ["TECHNOLOGY", "HEALTH"]
    ana.refused("personalization_paused")
    ana.refused("personalization_paused", limit=5, cursor=before["next_cursor"])
    ana.not_collected("personalization_paused", event(saved))
    assert ids(ana.latest()) == ids(latest)
    assert ana.rows() == kept
    ana.update(state="ACTIVE")
    assert ids(ana.chain()) == ids(exposed)
    assert len(ana.page(5, cursor=before["next_cursor"])["results"]) == 5

    # Reset erases what was learned; saves and Opinions stay and no longer count.
    ana.call("put", dismissal)
    others = bruno.rows()
    clock["now"] += timedelta(minutes=1)
    reset = ana.call("post", "/api/recommendation/reset")
    CHECK["check_preferences"](reset)
    assert reset["areas"] == [] and reset["notice_seen"]
    for model in DERIVED:
        assert not model.objects.filter(user=ana.user).exists(), model
    assert ana.rows() == {"RecommendationPreference": 1, "Bookmark": 1, "Position": 1}
    assert Opinion.objects.filter(pk=opinion["id"], body=OPINION_BODY).exists()
    ana.refused("invalid_cursor", status=400, limit=5, cursor=before["next_cursor"])
    after = ana.chain()
    assert ids(after) == ids(latest)
    assert all(card["recommendation"] is None for card in after)
    sweep()
    assert ana.chain() == after
    integrity()

    # A new signal starts again from nothing.
    clock["now"] += timedelta(minutes=1)
    ana.call("put", f"/api/bookmarks/{stories['museum-textiles'].pk}")
    sweep()
    assert ana.page()["personalized"]
    cursors.append(ana.page(5)["next_cursor"])
    assert InterestProfileEntry.objects.filter(profile__user=ana.user).count() == 1
    integrity()

    # Erasure: nothing of the account is left, and the other reader keeps everything.
    call_command("account_delete", "--user", "ana-reader", "--apply", stdout=StringIO())
    assert ana.rows() == {} and bruno.rows() == others
    assert not InterestProfileEntry.objects.exclude(profile__user=bruno.user).exists()
    assert not Opinion.objects.filter(body=OPINION_BODY).exists()
    assert bruno.chain() == unsigned
    integrity()

    assert_nothing_private(log, cursors, [ana, bruno])


def assert_nothing_private(lines, cursors, readers):
    ours = [line for line in lines if line["name"].startswith("pulso.")]
    assert {line["name"] for line in ours} >= {
        "pulso.recommendation.for_you",
        "pulso.recommendation.controls",
        "pulso.recommendation.profiles",
        "pulso.recommendation.reading_events",
        "pulso.accounts.deletion",
    }
    assert all(cursors)
    texts = [card for area in InterestArea for card in (area.value, area.value.lower())]
    texts += [*cursors, *(reader.user.username for reader in readers), OPINION_BODY]
    # A Story or account ID, as its own number.
    numbers = re.compile(r"(?<![\d.])[78]0000\d\d(?!\d)|(?<![\d.])70001\d\d(?!\d)")
    for line in ours:
        written = json.dumps(line)
        assert not numbers.search(written), line
        assert not [text for text in texts if text in written], line
        assert not [key for key in line if PRIVATE_KEY.search(key)]


# Contract evidence -----------------------------------------------------------


def renumbered(document):
    """Number articles, syntheses and elements in order of appearance; name the cursors."""

    numbers = {}

    def rename(kind, value):
        known = numbers.setdefault(kind, {})
        return known.setdefault(value, len(known) + 1)

    def walk(value, inside=None):
        if isinstance(value, list):
            return [walk(item, inside) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if key == "next_cursor" and item is not None:
                result[key] = f"loop-cursor-{rename('cursor', item)}"
            elif key == "synthesis_id" and item is not None:
                result[key] = str(rename(key, item))
            elif key == "article_ids":
                result[key] = [str(rename("article_id", each)) for each in item]
            elif key == "id" and inside == "elements":
                result[key] = str(rename("element_id", item))
            else:
                result[key] = walk(item, key)
        return result

    return walk(document)


def test_the_evidence_for_the_app_is_what_the_server_answers(stories, clock):
    ana, bruno = Reader("ana-reader"), Reader("bruno-reader")
    limit = 8

    def two_pages(reader):
        first = reader.page(limit)
        return [first, reader.page(limit, cursor=first["next_cursor"])]

    produced = {
        "first_use": ana.call("get", PREFERENCES),
        "reader": {
            "preferences": ana.update(notice_version=1, areas=["TECHNOLOGY", "HEALTH"]),
        },
        "other": {"preferences": bruno.update(notice_version=1)},
    }
    ana.call("put", f"/api/bookmarks/{stories['phone-battery-solid'].pk}")
    ana.report(event(stories["satellite-internet-village"], "STORY_READ"))
    sweep()
    produced["reader"]["pages"] = two_pages(ana)
    produced["other"]["pages"] = two_pages(bruno)
    first = produced["reader"]["pages"][0]["results"][0]["id"]
    produced["reader"]["dismissal"] = ana.call("put", f"/api/recommendation/dismissals/{first}")
    produced["reader"]["after_dismissal"] = ana.page(limit)
    assert first not in ids(produced["reader"]["after_dismissal"]["results"])
    produced["reader"]["paused"] = ana.update(state="PAUSED")
    ana.update(state="ACTIVE")
    clock["now"] += timedelta(minutes=1)
    produced["reader"]["after_reset"] = {
        "preferences": ana.call("post", "/api/recommendation/reset"),
        "page": ana.page(limit),
    }

    document = json.loads(json.dumps(renumbered(produced)))
    CHECK["check_loop"](document)
    if os.environ.get("PULSO_WRITE_RECOMMENDATION_LOOP_FIXTURE") == "1":
        FIXTURE.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    assert document == json.loads(FIXTURE.read_text())
