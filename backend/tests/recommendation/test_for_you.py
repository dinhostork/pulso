"""GET /api/feed/for-you (#140): one frozen order, followed page by page, that stores nothing."""

import io
import json
import logging
import re
import runpy
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from celery.app.task import Task
from django.contrib.auth import get_user_model
from django.core.servers.basehttp import WSGIRequestHandler
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from config.logging import JsonLinesFormatter
from news.models import Story, StoryEmbedding
from opinions.models import Position
from reading.models import Bookmark
from recommendation.application import for_you, for_you_cursor, ordering
from recommendation.application.area_vectors import AreaVectors
from recommendation.application.dismissals import dismiss_story, undo_dismissal
from recommendation.application.for_you_cursor import FrozenOrder, InvalidCursor
from recommendation.application.preferences import reset_recommendation, update_preferences
from recommendation.application.profiles import rebuild_profile
from recommendation.application.ranking_model import RankingModel
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.domain.ranking import KindWeights, RankedCard, Reason
from recommendation.models import InterestProfile, RecommendationPreference, StoryDismissal
from tests.recommendation.test_ranking_signals import MODEL, make_impression, story_with

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
URL = "/api/feed/for-you"
CHECK = runpy.run_path(
    str(Path(__file__).resolve().parents[3] / "docs/contracts/recommendation/check.py")
)
AREAS = list(InterestArea)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr("django.utils.timezone.now", lambda: state["now"])
    # Signatures carry a timestamp of their own.
    monkeypatch.setattr("django.core.signing.time.time", lambda: state["now"].timestamp())
    return state


@pytest.fixture(autouse=True)
def one_axis_for_each_area(monkeypatch):
    vectors = AreaVectors("areas-v1:test", np.eye(len(AREAS)))
    monkeypatch.setattr(ordering, "area_vectors", lambda _: vectors)


@pytest.fixture(autouse=True)
def fixed_seed(monkeypatch):
    monkeypatch.setattr(for_you.secrets, "token_hex", lambda _: "seed")


@pytest.fixture
def records():
    """What the service writes to its log, as JSON lines."""

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLinesFormatter())
    logger = logging.getLogger("pulso.recommendation.for_you")
    logger.addHandler(handler)
    yield lambda: [json.loads(line) for line in stream.getvalue().splitlines()]
    logger.removeHandler(handler)


def make_reader(name="reader", *, areas=()):
    user = get_user_model().objects.create_user(username=name)
    update_preferences(user.pk, areas=areas, acknowledge_notice=True)
    return user


@pytest.fixture
def reader():
    return make_reader()


def client_of(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def make_stories(count, *, first_hour=0):
    """Latest first. Each Story leans to one area and slightly to the next."""

    stories = []
    for number in range(count):
        at = NOW - timedelta(hours=first_hour + number)
        story = story_with(created_at=at, last_published_at=at)
        vector = [0.0] * len(AREAS)
        vector[number % len(AREAS)] = 1.0
        vector[(number + 1) % len(AREAS)] = 0.1 + number / 1000
        StoryEmbedding.objects.create(
            story=story, model_key=MODEL, dimension=len(AREAS), vector=vector, member_count=1
        )
        stories.append(story)
    return stories


def get(user, *, status=200, **query):
    response = client_of(user).get(URL, query)
    assert response.status_code == status, response.content
    return response.json()


def ids(page):
    return [int(card["id"]) for card in page["results"]]


def follow(user, limit, first=None):
    """Every page from `first`, or from a new order."""

    pages = [first or get(user, limit=limit)]
    while cursor := pages[-1]["next_cursor"]:
        pages.append(get(user, limit=limit, cursor=cursor))
    return pages


def chain(pages):
    return [pk for page in pages for pk in ids(page)]


def reasons(page):
    return {int(card["id"]): card["recommendation"]["reason"] for card in page["results"]}


# --- the page ------------------------------------------------------------------------


def test_a_personalized_chain_follows_the_contract():
    stories = make_stories(45)
    reader = make_reader(areas=[InterestArea.HEALTH])
    Bookmark.objects.create(user=reader, story=stories[3])
    pages = follow(reader, 20)
    for page in pages:
        CHECK["validate"](page)
        CHECK["check_page"](page)
    assert [len(page["results"]) for page in pages] == [20, 20, 5]
    assert sorted(chain(pages)) == sorted(story.pk for story in stories)
    cards = [card for page in pages for card in page["results"]]
    assert {card["recommendation"]["area"] for card in cards} == {None, "HEALTH"}
    assert {card["recommendation"]["reason"] for card in cards} == {
        "INTEREST_AREA",
        "SIMILAR_TO_SAVED",
        "RECENT",
        "EXPLORATION",
    }
    assert [int(c["id"]) for c in cards if c["viewer"]["bookmarked"]] == [stories[3].pk]


def test_the_response_is_private_and_needs_an_account(reader):
    response = client_of(reader).get(URL)
    assert response["Cache-Control"] == "private, no-store"
    assert response.json() == {
        "ordering": "for_you_v1",
        "personalized": False,
        "results": [],
        "next_cursor": None,
    }
    assert APIClient().get(URL).status_code == 401
    assert client_of(reader).post(URL).status_code == 405
    for query in ({"limit": 0}, {"limit": 51}, {"cursor": "a" * 4097}, {"user_id": 1}):
        assert get(reader, status=400, **query)["code"] == "validation_error"


def test_without_signals_the_order_is_latest(reader):
    stories = make_stories(12)
    dismiss_story(user_id=reader.pk, story_id=stories[2].pk)
    pages = follow(reader, 5)
    latest = client_of(reader).get("/api/feed", {"limit": 50}).json()["results"]
    assert not any(page["personalized"] for page in pages)
    cards = [card for page in pages for card in page["results"]]
    assert all(card.pop("recommendation") is None for card in cards)
    # A dismissal hides its Story and changes nothing else.
    assert cards == [card for card in latest if card["id"] != str(stories[2].pk)]


def test_the_order_ends_after_200_stories(reader):
    story_ids = [story.pk for story in make_stories(203)]
    pages = follow(reader, 50)
    assert [len(page["results"]) for page in pages] == [50] * 4
    assert chain(pages) == story_ids[:200]


def test_a_story_has_the_same_facts_for_every_reader_in_latest_and_in_detail():
    stories = make_stories(30)
    first = make_reader("a", areas=[InterestArea.HEALTH])
    second = make_reader("b", areas=[InterestArea.TECHNOLOGY])
    Bookmark.objects.create(user=second, story=stories[0])
    pages = [get(first, limit=50), get(second, limit=50)]
    assert ids(pages[0]) != ids(pages[1])
    latest = client_of(first).get("/api/feed", {"limit": 50}).json()
    by_id = {card["id"]: CHECK["facts"](card) for card in latest["results"]}
    for page in pages:
        assert {card["id"]: CHECK["facts"](card) for card in page["results"]} == by_id
    card = pages[0]["results"][0]
    detail = client_of(first).get(f"/api/stories/{card['id']}").json()
    assert CHECK["facts"](card).items() <= detail.items()


# --- a stable chain ------------------------------------------------------------------


def test_the_chain_stays_stable_while_stories_and_signals_change():
    stories = make_stories(45)
    reader = make_reader(areas=[InterestArea.HEALTH])
    expected = chain(follow(reader, 10))
    first = get(reader, limit=10)
    assert ids(first) == expected[:10]

    archived, stale, dismissed, undone = expected[12], expected[20], expected[31], expected[33]
    Story.objects.filter(pk=archived).update(status=Story.Status.ARCHIVED)
    Story.objects.filter(pk=stale).update(refresh_state=Story.RefreshState.STALE)
    dismiss_story(user_id=reader.pk, story_id=dismissed)
    dismiss_story(user_id=reader.pk, story_id=undone)
    undo_dismissal(user_id=reader.pk, story_id=undone)
    make_stories(3, first_hour=-3)
    Bookmark.objects.create(user=reader, story=stories[0])
    update_preferences(reader.pk, areas=[InterestArea.TECHNOLOGY])

    pages = follow(reader, 10, first)
    assert chain(pages) == [pk for pk in expected if pk not in {archived, stale, dismissed}]
    # Later Stories fill the places, so only the last page is short.
    assert [len(page["results"]) for page in pages] == [10, 10, 10, 10, 2]


def test_a_passed_story_does_not_come_back_but_one_still_ahead_does(reader):
    story_ids = [story.pk for story in make_stories(6)]
    behind, ahead = story_ids[2], story_ids[5]
    stale = Story.objects.filter(pk__in=[behind, ahead])
    first = get(reader, limit=2)
    stale.update(refresh_state=Story.RefreshState.STALE)
    second = get(reader, limit=1, status=400, cursor=first["next_cursor"])
    assert second["code"] == "invalid_cursor"
    second = get(reader, limit=2, cursor=first["next_cursor"])
    assert (ids(second), second["next_cursor"]) == (story_ids[3:5], None)

    first = get(reader, limit=1)
    assert ids(first) == [story_ids[0]]
    second = get(reader, limit=1, cursor=first["next_cursor"])
    third = get(reader, limit=1, cursor=second["next_cursor"])
    assert ids(third) == [story_ids[3]]
    stale.update(refresh_state=Story.RefreshState.CURRENT)
    # The second order was frozen while both were being refreshed, so it never had them.
    assert chain(follow(reader, 1, third)) == story_ids[3:5]


def test_a_story_that_recovers_before_its_place_is_shown(reader):
    story_ids = [story.pk for story in make_stories(5)]
    first = get(reader, limit=1)
    last = Story.objects.filter(pk=story_ids[4])
    last.update(refresh_state=Story.RefreshState.STALE)
    second = get(reader, limit=1, cursor=first["next_cursor"])
    last.update(refresh_state=Story.RefreshState.CURRENT)
    assert chain([first, *follow(reader, 1, second)]) == story_ids


def test_a_repeated_request_for_a_page_gives_the_same_page():
    make_stories(30)
    reader = make_reader(areas=[InterestArea.HEALTH])
    cursor = get(reader, limit=10)["next_cursor"]
    assert get(reader, limit=10, cursor=cursor) == get(reader, limit=10, cursor=cursor)


# --- the cursor ----------------------------------------------------------------------


def test_a_cursor_that_does_not_belong_to_this_request_is_refused(reader, clock):
    make_stories(6)
    cursor = get(reader, limit=2)["next_cursor"]
    latest = client_of(reader).get("/api/feed", {"limit": 2}).json()["next_cursor"]
    for value in (cursor[:-1], "x" + cursor, "v1.unsigned", latest):
        assert get(reader, status=400, limit=2, cursor=value) == {
            "code": "invalid_cursor",
            "detail": "The cursor is invalid or expired.",
        }
    assert get(reader, status=400, limit=3, cursor=cursor)["code"] == "invalid_cursor"
    other = make_reader("other")
    assert get(other, status=400, limit=2, cursor=cursor)["code"] == "invalid_cursor"

    clock["now"] = NOW + timedelta(hours=24, seconds=-1)
    assert get(reader, limit=2, cursor=cursor)
    clock["now"] = NOW + timedelta(hours=24)
    assert get(reader, status=400, limit=2, cursor=cursor)["code"] == "invalid_cursor"


def test_a_cursor_from_before_a_reset_is_refused(reader, clock):
    make_stories(6)
    first = get(reader, limit=2)["next_cursor"]
    clock["now"] += timedelta(minutes=1)
    reset_recommendation(reader.pk)
    second = get(reader, limit=2)["next_cursor"]
    clock["now"] += timedelta(minutes=1)
    reset_recommendation(reader.pk)
    for cursor in (first, second):
        assert get(reader, status=400, limit=2, cursor=cursor)["code"] == "invalid_cursor"


def test_a_reset_during_ranking_leaves_no_usable_cursor(monkeypatch, clock):
    """The cursor is signed after the reset, from signals the reset deleted."""

    stories = make_stories(20)
    reader = make_reader()
    Bookmark.objects.create(user=reader, story=stories[0])

    def reset():
        with connections["default"].temporary_connection():
            reset_recommendation(reader.pk)

    def order_then_reset(*args, **kwargs):
        result = ordering.personal_order(*args, **kwargs)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(reset).result(timeout=8)
        return result

    monkeypatch.setattr(for_you, "personal_order", order_then_reset)
    page = get(reader, limit=5)
    assert page["personalized"]
    monkeypatch.undo()
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)
    monkeypatch.setattr("django.core.signing.time.time", NOW.timestamp)
    error = get(reader, status=400, limit=5, cursor=page["next_cursor"])
    assert error["code"] == "invalid_cursor"


def test_the_cursor_keeps_every_reason_and_stays_short():
    meanings = list(for_you_cursor._CODES.values())
    assert {reason for reason, _ in meanings} == {None, *Reason}
    assert {area for _, area in meanings} == {None, *InterestArea}
    cards = tuple(
        RankedCard(9 * 10**18 + (number * 7919**2) % 10**6, *meanings[number * 31 % len(meanings)])
        for number in range(200)
    )
    order = FrozenOrder(cards, True, "model-v1:0123456789abcdef")
    binding = {"user_id": 2**62, "page_size": 50, "signals_since": NOW}
    token = for_you_cursor.encode(order, **binding)
    assert for_you_cursor.decode(token, **binding) == order
    assert len(token) < 2048


def test_a_cursor_of_another_version_is_refused(monkeypatch):
    binding = {"user_id": 1, "page_size": 20, "signals_since": None}
    token = for_you_cursor.encode(FrozenOrder((RankedCard(1),), False, "rule-v1:0"), **binding)
    monkeypatch.setattr(for_you_cursor, "VERSION", 2)
    with pytest.raises(InvalidCursor):
        for_you_cursor.decode(token, **binding)


# --- pause and notice ----------------------------------------------------------------


def test_a_paused_or_uninformed_account_is_refused_before_any_signal_is_read(settings):
    make_stories(6)
    reader = make_reader(areas=[InterestArea.HEALTH])
    cursor = get(reader, limit=2)["next_cursor"]

    def refusal(user, **query):
        with CaptureQueriesContext(connection) as captured:
            code = get(user, status=409, **query)["code"]
        read = " ".join(item["sql"] for item in captured)
        assert "recommendation_recommendationpreference" in read
        for table in ("reading_", "opinions_", "news_", "interest"):
            assert table not in read
        return code

    new = get_user_model().objects.create_user(username="new")
    assert refusal(new) == "notice_required"
    settings.RECOMMENDATION_NOTICE_VERSION = 2
    assert refusal(reader, limit=2, cursor=cursor) == "notice_required"
    # The pause outranks the notice, and both outrank a bad cursor.
    update_preferences(reader.pk, state=PreferenceState.PAUSED)
    assert refusal(reader) == "personalization_paused"
    assert refusal(reader, limit=2, cursor="x") == "personalization_paused"
    assert not RecommendationPreference.objects.filter(user=new).exists()


# --- signals -------------------------------------------------------------------------


def test_changing_every_position_value_leaves_the_response_byte_identical():
    """ADR-0008: agreement never influences what a reader is shown."""

    stories = make_stories(40)
    reader = make_reader()
    for story in stories[:6]:
        Position.objects.create(
            user=reader,
            story=story,
            value="SUPPORT",
            state="ACTIVE",
            declared_at=NOW - timedelta(days=1),
            changed_at=NOW - timedelta(days=1),
        )
    client = client_of(reader)
    before = client.get(URL, {"limit": 30})
    assert "SIMILAR_TO_DISCUSSED" in reasons(before.json()).values()
    Position.objects.update(value="OPPOSE", changed_at=NOW)
    assert client.get(URL, {"limit": 30}).content == before.content


def test_exposure_counts_only_since_the_last_reset(clock):
    stories = make_stories(24)
    saved, similar = stories[8], stories[0]
    reader = make_reader()
    Bookmark.objects.create(user=reader, story=saved)
    assert reasons(get(reader, limit=50))[similar.pk] == "SIMILAR_TO_SAVED"
    for _ in range(3):
        make_impression(reader, similar, at=NOW)
    assert reasons(get(reader, limit=50))[similar.pk] != "SIMILAR_TO_SAVED"

    clock["now"] = NOW + timedelta(minutes=5)
    reset_recommendation(reader.pk)
    clock["now"] = NOW + timedelta(minutes=6)
    # Reports from before the reset that arrive after it.
    for _ in range(3):
        make_impression(reader, similar, at=NOW)
    assert get(reader)["personalized"] is False
    Bookmark.objects.all().delete()
    Bookmark.objects.create(user=reader, story=saved)
    assert reasons(get(reader, limit=50))[similar.pk] == "SIMILAR_TO_SAVED"


def test_a_dismissal_hides_its_story_for_90_days(reader, clock):
    stories = make_stories(3)
    dismiss_story(user_id=reader.pk, story_id=stories[1].pk)
    assert ids(get(reader)) == [stories[0].pk, stories[2].pk]
    clock["now"] = NOW + timedelta(days=90, seconds=1)
    assert ids(get(reader)) == [story.pk for story in stories]


def test_exploration_changes_with_each_refresh_unless_the_seed_is_fixed(monkeypatch):
    make_stories(80)
    reader = make_reader(areas=[InterestArea.HEALTH])
    assert ids(get(reader)) == ids(get(reader))
    monkeypatch.undo()
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)
    monkeypatch.setattr(
        ordering, "area_vectors", lambda _: AreaVectors("areas-v1:test", np.eye(len(AREAS)))
    )
    explored = {
        tuple(pk for pk, reason in reasons(get(reader)).items() if reason == "EXPLORATION")
        for _ in range(5)
    }
    assert len(explored) > 1


# --- the ranker ----------------------------------------------------------------------


def test_the_setting_chooses_the_ranker_and_an_unusable_model_means_the_rule(
    records, monkeypatch, settings
):
    make_stories(5)
    reader = make_reader(areas=[InterestArea.HEALTH])
    # The deterministic test embeddings are not the ones the model was trained for.
    get(reader)
    monkeypatch.setattr(ordering, "ranking_model", lambda _: RankingModel(KindWeights(read=0.5)))
    get(reader)
    settings.RECOMMENDATION_RANKER = "rule"
    get(reader)
    used = [(item["ranker"], item["fallback_reason"]) for item in records()]
    assert used == [("rule", "other_embedding_model"), ("model", None), ("rule", None)]
    keys = [item["ranking_key"] for item in records()]
    assert keys[0] == keys[2] != keys[1]
    assert keys[0].startswith("rule-v1:") and keys[1].startswith("model-v1:")


def test_a_failure_to_rank_is_an_error_and_never_another_order(records, monkeypatch):
    make_stories(3)
    reader = make_reader(areas=[InterestArea.HEALTH])

    def fail(*args, **kwargs):
        raise ValueError(f"story {reader.pk}")

    monkeypatch.setattr(ordering, "rank", fail)
    client = client_of(reader)
    client.raise_request_exception = False
    assert client.get(URL).status_code == 500
    (record,) = records()
    assert (record["level"], record["outcome"]) == ("ERROR", "failed")
    assert record["exception_class"] == "ValueError"
    assert "story" not in json.dumps(record)


# --- cost, writes and logs -----------------------------------------------------------


def test_reading_writes_nothing_and_dispatches_nothing(monkeypatch):
    stories = make_stories(30)
    reader = make_reader(areas=[InterestArea.HEALTH])
    Bookmark.objects.create(user=reader, story=stories[0])

    def refuse(*args, **kwargs):
        raise AssertionError("a GET dispatched a task")

    monkeypatch.setattr(Task, "apply_async", refuse)
    with CaptureQueriesContext(connection) as captured:
        follow(reader, 10)
    assert {item["sql"].split()[0] for item in captured} == {"BEGIN", "SET", "SELECT", "COMMIT"}
    assert not InterestProfile.objects.exists() and not StoryDismissal.objects.exists()


def test_the_number_of_statements_is_fixed(settings):
    """Measured, with authentication and the transaction. The issue allows 25 and 15."""

    stories = make_stories(60)
    reader = make_reader(areas=[InterestArea.HEALTH])

    def cost(**query):
        with CaptureQueriesContext(connection) as captured:
            page = get(reader, **query)
        assert len(page["results"]) == query["limit"]
        return len(captured), page["next_cursor"]

    def add_signals(some):
        for story in some:
            Bookmark.objects.create(user=reader, story=story)
        for story in some:
            dismiss_story(user_id=reader.pk, story_id=story.pk + 20)

    figures = {}
    add_signals(stories[:1])
    for signals in ("one", "many"):
        for stored in (False, True):
            if stored:
                rebuild_profile(reader.pk)
            for limit in (1, 30):
                first, cursor = cost(limit=limit)
                later, _ = cost(limit=1, cursor=get(reader, limit=1)["next_cursor"])
                assert cursor
                figures.setdefault((stored, "first"), set()).add(first)
                figures.setdefault((stored, "later"), set()).add(later)
        if signals == "one":
            add_signals(stories[1:8])
    assert figures == {
        (False, "first"): {25},
        (True, "first"): {23},
        (False, "later"): {12},
        (True, "later"): {12},
    }


def test_the_log_has_counts_and_versions_and_no_reader_story_or_area(records):
    stories = make_stories(45)
    reader = make_reader(areas=[InterestArea.HEALTH])
    Bookmark.objects.create(user=reader, story=stories[0])
    page = get(reader, limit=20)
    get(reader, limit=20, cursor=page["next_cursor"])
    get(reader, status=400, cursor="x")
    first, second, refused = records()
    common = {"timestamp", "level", "logger", "message", "operation", "outcome", "duration_ms"}
    served = common | {"count", "personalized", "ranking_key"}
    assert set(second) == served
    assert set(first) == served | {
        "candidate_count",
        "ranker",
        "fallback_reason",
        "profile_stored",
        "affinity_count",
        "recent_count",
        "exploration_count",
        "affinity_shortfall",
        "exploration_shortfall",
    }
    assert (first["candidate_count"], first["count"], first["profile_stored"]) == (45, 20, False)
    slots = first["affinity_count"] + first["recent_count"] + first["exploration_count"]
    assert slots == 45
    assert (set(refused), refused["outcome"]) == (common, "invalid_cursor")


def test_the_development_server_logs_no_for_you_query(reader):
    make_stories(6)
    cursor = get(reader, limit=2)["next_cursor"]
    configured = logging.getHandlerByName("django_server")
    assert configured in logging.getLogger("django.server").handlers
    stream = io.StringIO()
    previous = configured.setStream(stream)
    request = object.__new__(WSGIRequestHandler)
    request.request = None
    try:
        for path, status in (
            (f"{URL}?limit=2&cursor={cursor}", "200"),
            (f"{URL}?cursor=x%20y", "400"),
            (f"{URL}", "409"),
            ("/api/feed?limit=2", "200"),
        ):
            request.log_message('"%s" %s %s', f"GET {path} HTTP/1.1", status, "12")
    finally:
        configured.setStream(previous)
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", line) for line in stream.getvalue().splitlines()]
    assert [line.split("] ", 1)[1] for line in lines] == [
        f'"GET {URL} HTTP/1.1" 200 12',
        f'"GET {URL} HTTP/1.1" 400 12',
        f'"GET {URL} HTTP/1.1" 409 12',
        '"GET /api/feed?limit=2 HTTP/1.1" 200 12',
    ]
