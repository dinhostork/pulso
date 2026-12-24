"""Reading events (#128): the gate, validation, idempotency, retention and erasure."""

import io
import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Queue
from time import monotonic, sleep

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.application.deletion import delete_account, preview_account_deletion
from news.models import Article, Story
from reading import tasks
from reading.application import impressions, reading_events
from reading.application.event_batches import MAX_BODY_BYTES
from reading.models import FeedImpression, ReadingEvent
from recommendation.models import RecommendationPreference
from recommendation.views import ReadingEventThrottle

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 23, 20, 10, tzinfo=UTC)
URL = "/api/reading-events"
SESSION = "b81f6f0a-3c7e-4e92-9d57-6a1c0e8f4d10"
CONTRACT = Path(__file__).resolve().parents[3] / "docs/contracts/recommendation"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    for module in (impressions, reading_events):
        monkeypatch.setattr(module, "_now", lambda: state["now"])
    return state


@pytest.fixture(autouse=True)
def fresh_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def reader():
    return make_reader("reader")


def make_reader(name, **preference):
    """An account that saw the current notice, unless `preference` says otherwise."""

    user = get_user_model().objects.create_user(username=name)
    values = {"notice_version": 1, "notice_seen_at": NOW} | preference
    RecommendationPreference.objects.create(user=user, **values)
    return user


def client_of(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def event(story_id, kind="STORY_OPENED", **changes):
    return {
        "event_id": str(uuid.uuid4()),
        "kind": kind,
        "story_id": str(story_id),
        "reading_session_id": SESSION,
        "duration_bucket": "FROM_30_TO_120S" if kind == "STORY_READ" else None,
        "article_id": None,
        "policy_version": 1,
        "occurred_at": "2026-12-23T20:05:00Z",
        **changes,
    }


def post(user, *events, **body):
    return client_of(user).post(URL, {"events": list(events), **body}, format="json")


def outcomes(response):
    assert response.status_code == 200, response.content
    return [(item["outcome"], item["code"]) for item in response.json()["results"]]


def make_row(user, story, **changes):
    values = {
        "event_id": uuid.uuid4(),
        "reading_session_id": uuid.uuid4(),
        "kind": "STORY_OPENED",
        "policy_version": 1,
        "occurred_at": NOW,
        "received_at": NOW,
    }
    return ReadingEvent.objects.create(user=user, story=story, **(values | changes))


def make_impression(user, story, surface="FOR_YOU_FEED", received_at=NOW):
    return FeedImpression.objects.create(
        user=user,
        story=story,
        original_story_id=story.pk,
        event_id=uuid.uuid4(),
        feed_session_id=uuid.uuid4(),
        position=0,
        surface=surface,
        policy_version=1,
        occurred_at=received_at,
        received_at=received_at,
    )


# --- acceptance ----------------------------------------------------------------------


def test_the_contract_batch_is_stored_and_a_replay_stores_nothing(make_story, reader, clock):
    clock["now"] = datetime(2026, 12, 22, 20, 7, tzinfo=UTC)
    contract = json.loads((CONTRACT / "reading-events.json").read_text())
    story, article = make_story(1)
    known = contract["request"]["events"][0]["story_id"]
    source = contract["request"]["events"][1]["article_id"]
    events = [
        {
            **item,
            "story_id": str(story.pk) if item["story_id"] == known else "999999",
            "article_id": str(article.pk) if item["article_id"] == source else None,
        }
        for item in contract["request"]["events"]
    ]

    # The contract shows the third event as a replay.
    assert outcomes(post(reader, events[2])) == [("accepted", None)]
    response = post(reader, *events)
    assert outcomes(response) == [
        (item["outcome"], item["code"]) for item in contract["response"]["results"]
    ]
    assert [item["event_id"] for item in response.json()["results"]] == [
        item["event_id"] for item in events
    ]
    assert response["Cache-Control"] == "private, no-store"

    before = list(ReadingEvent.objects.order_by("pk").values())
    assert len(before) == 3
    assert outcomes(post(reader, *events))[:3] == [("duplicate", None)] * 3
    assert list(ReadingEvent.objects.order_by("pk").values()) == before


def test_a_session_has_one_open_one_read_and_one_open_for_each_source(make_story, reader):
    story, article = make_story(1)
    other, second_article = make_story(2)
    first = [
        event(story.pk),
        event(story.pk, "STORY_READ"),
        event(story.pk, "SOURCE_OPENED", article_id=str(article.pk)),
        event(story.pk, "SOURCE_OPENED", article_id=str(second_article.pk)),
        event(other.pk),
        event(story.pk, reading_session_id=str(uuid.uuid4())),
    ]
    assert outcomes(post(reader, *first)) == [("accepted", None)] * 6
    again = [
        event(story.pk),
        event(story.pk, "STORY_READ", duration_bucket="OVER_120S"),
        event(story.pk, "SOURCE_OPENED", article_id=str(article.pk)),
        {**first[0], "kind": "STORY_READ", "duration_bucket": "UNDER_10S"},
    ]
    assert outcomes(post(reader, *again)) == [("rejected", "event_conflict")] * 4
    assert ReadingEvent.objects.count() == 6
    # Keys belong to one account.
    assert outcomes(post(make_reader("other"), first[0])) == [("accepted", None)]


def test_unknown_references_are_rejected_one_by_one_and_archived_stories_accepted(
    make_story, reader
):
    archived, _ = make_story(1, status=Story.Status.ARCHIVED)
    response = post(
        reader,
        event(archived.pk),
        event(999_999),
        event(archived.pk, "SOURCE_OPENED", article_id="999999"),
    )
    assert outcomes(response) == [
        ("accepted", None),
        ("rejected", "story_not_found"),
        ("rejected", "article_not_found"),
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"seconds": 42},
        {"url": "https://example.org"},
        {"user_id": "2"},
        {"kind": "STORY_SHARED"},
        {"kind": ["STORY_OPENED"]},
        {"kind": "STORY_READ"},
        {"kind": "STORY_READ", "duration_bucket": 42},
        {"kind": "STORY_READ", "duration_bucket": "42S"},
        {"kind": "STORY_READ", "duration_bucket": "UNDER_10S", "article_id": "1"},
        {"duration_bucket": "UNDER_10S"},
        {"article_id": "1"},
        {"kind": "SOURCE_OPENED"},
        {"kind": "SOURCE_OPENED", "article_id": 1},
        {"kind": "SOURCE_OPENED", "article_id": "1", "duration_bucket": "UNDER_10S"},
        {"story_id": "01"},
        {"reading_session_id": "session"},
        {"event_id": None},
        {"policy_version": 2},
        {"policy_version": True},
        {"occurred_at": "2026-12-23T20:05:00"},
        {"occurred_at": "2026-12-22T20:09:59Z"},
        {"occurred_at": "2026-12-23T20:15:01Z"},
    ],
)
def test_one_invalid_event_fails_the_whole_batch(make_story, reader, changes):
    story, _ = make_story(1)
    response = post(reader, event(story.pk), {**event(story.pk), **changes})
    assert response.status_code == 400
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["fields"] and all(name.startswith("events[1]") for name in body["fields"])
    assert not ReadingEvent.objects.exists()


def test_batch_and_transport_limits(make_story, reader):
    story, _ = make_story(1)
    missing = event(story.pk)
    del missing["article_id"]
    for events in ([], [event(story.pk)] * 21, [missing], ["text"]):
        assert post(reader, *events).status_code == 400
    assert post(reader, event(story.pk), user_id="2").status_code == 400
    at_window = [event(story.pk, occurred_at="2026-12-22T20:10:00Z")]
    at_window.append(event(story.pk, "STORY_READ", occurred_at="2026-12-23T20:15:00Z"))
    assert outcomes(post(reader, *at_window)) == [("accepted", None)] * 2

    client = client_of(reader)
    raw = json.dumps({"events": [event(story.pk, reading_session_id=str(uuid.uuid4()))]})
    padded = raw + " " * (MAX_BODY_BYTES - len(raw))
    assert client.post(URL, padded, content_type="application/json").status_code == 200
    too_large = client.post(URL, padded + " ", content_type="application/json")
    assert (too_large.status_code, too_large.json()["code"]) == (413, "request_too_large")
    assert client.post(URL, raw, content_type="text/plain").status_code == 400
    assert client.get(URL).status_code == 405
    assert APIClient().post(URL, raw, content_type="application/json").status_code == 401
    assert ReadingEvent.objects.count() == 3


def test_throttle_is_per_account(make_story, reader, monkeypatch):
    story, _ = make_story(1)
    assert ReadingEventThrottle().get_rate() == "60/min"
    monkeypatch.setattr(ReadingEventThrottle, "rate", "1/min", raising=False)
    assert post(reader, event(story.pk)).status_code == 200
    limited = post(reader, event(story.pk))
    assert (limited.status_code, limited.json()["code"]) == (429, "rate_limited")
    assert post(make_reader("other"), event(story.pk)).status_code == 200


def test_a_batch_costs_a_bounded_number_of_statements(make_story, reader):
    stories = [make_story(number) for number in range(1, 21)]
    batch = [
        event(story.pk, "SOURCE_OPENED", article_id=str(article.pk)) for story, article in stories
    ]
    with CaptureQueriesContext(connection) as captured:
        assert outcomes(post(reader, *batch)) == [("accepted", None)] * 20
    # Preference, Stories, Articles and replays, then one savepoint insert for each event.
    selects = [query for query in captured if query["sql"].startswith("SELECT")]
    inserts = [query for query in captured if query["sql"].startswith("INSERT")]
    assert (len(selects), len(inserts)) == (4, 20)


# --- the preference gate -------------------------------------------------------------


@pytest.mark.parametrize(
    ("preference", "code"),
    [
        (None, "notice_required"),
        ({"notice_version": None, "notice_seen_at": None}, "notice_required"),
        ({"notice_version": 2}, "notice_required"),
        ({"state": "PAUSED", "paused_at": NOW}, "personalization_paused"),
        (
            {"state": "PAUSED", "paused_at": NOW, "notice_version": None, "notice_seen_at": None},
            "personalization_paused",
        ),
    ],
)
def test_nothing_is_stored_before_the_notice_or_while_paused(make_story, preference, code):
    story, _ = make_story(1)
    if preference is None:
        user = get_user_model().objects.create_user(username="no-row")
    else:
        user = make_reader("gated", **preference)
    before = list(RecommendationPreference.objects.values())
    response = post(user, event(story.pk))
    documented = {
        item["body"]["code"]: item
        for item in json.loads((CONTRACT / "errors.json").read_text())["examples"]
    }[code]
    assert (response.status_code, response.json()) == (documented["status"], documented["body"])
    assert not ReadingEvent.objects.exists()
    assert list(RecommendationPreference.objects.values()) == before


def test_an_event_in_flight_is_refused_once_a_pause_commits(make_story, reader):
    story, _ = make_story(1)
    pid = Queue()

    def deliver():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            return post(reader, event(story.pk))

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            preference = RecommendationPreference.objects.select_for_update().get(user=reader)
            future = pool.submit(deliver)
            waiting, deadline = pid.get(timeout=5), monotonic() + 5
            with connection.cursor() as cursor:
                while True:
                    cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [waiting])
                    if cursor.fetchone()[0]:
                        break
                    assert not future.done() and monotonic() < deadline
                    sleep(0.01)
            preference.state, preference.paused_at = "PAUSED", NOW
            preference.save()
        response = future.result(timeout=8)
    assert (response.status_code, response.json()["code"]) == (409, "personalization_paused")
    assert not ReadingEvent.objects.exists()


# --- rows ----------------------------------------------------------------------------


def test_stored_columns_are_exactly_the_documented_ones():
    """A new column needs a decision: no exact time, URL, text, device or location."""

    assert {
        field.column: field.get_internal_type()
        for field in ReadingEvent._meta.local_concrete_fields
    } == {
        "id": "BigAutoField",
        "user_id": "ForeignKey",
        "story_id": "ForeignKey",
        "article_id": "ForeignKey",
        "event_id": "UUIDField",
        "reading_session_id": "UUIDField",
        "kind": "CharField",
        "duration_bucket": "CharField",
        "policy_version": "PositiveSmallIntegerField",
        "occurred_at": "DateTimeField",
        "received_at": "DateTimeField",
    }
    for outside in (get_user_model(), Story, Article):
        related = {relation.related_model for relation in outside._meta.related_objects}
        assert ReadingEvent not in related


@pytest.mark.parametrize(
    ("constraint", "changes"),
    [
        ("kind_fields_valid", {"kind": "STORY_READ"}),
        ("kind_fields_valid", {"kind": "STORY_READ", "duration_bucket": "42S"}),
        ("kind_fields_valid", {"duration_bucket": "UNDER_10S"}),
        ("kind_fields_valid", {"kind": "SOURCE_OPENED"}),
        ("kind_fields_valid", {"article": True}),
        ("kind_fields_valid", {"kind": "LIKED"}),
        ("policy_version_valid", {"policy_version": 0}),
    ],
)
def test_the_database_rejects_an_incoherent_event(make_story, reader, constraint, changes):
    story, article = make_story(1)
    changes = {key: article if value is True else value for key, value in changes.items()}
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        make_row(reader, story, **changes)


def test_story_cleanup_and_account_deletion_remove_events(make_story, reader):
    story, _ = make_story(1)
    kept, _ = make_story(2)
    other = make_reader("other")
    for user in (reader, other):
        make_row(user, story)
        make_row(user, kept)
    story.delete()
    assert ReadingEvent.objects.count() == 2
    assert preview_account_deletion(reader).reading.reading_events == 1
    assert delete_account(reader).reading.reading_events == 1
    assert list(ReadingEvent.objects.values_list("user_id", flat=True)) == [other.pk]


def test_reset_erasure_removes_one_accounts_ranking_history_only(make_story, reader):
    story, _ = make_story(1)
    other = make_reader("other")
    for user in (reader, other):
        make_row(user, story)
        make_impression(user, story)
        make_impression(user, story, surface="HOME_FEED")
    erased = reading_events.erase_reading_history(reader.pk)
    assert (erased.reading_events, erased.for_you_impressions) == (1, 1)
    assert list(ReadingEvent.objects.values_list("user_id", flat=True)) == [other.pk]
    assert set(FeedImpression.objects.values_list("user_id", "surface")) == {
        (reader.pk, "HOME_FEED"),
        (other.pk, "HOME_FEED"),
        (other.pk, "FOR_YOU_FEED"),
    }


# --- retention -----------------------------------------------------------------------


def test_the_scheduled_tasks_delete_rows_past_thirty_days(make_story, reader, monkeypatch):
    story, _ = make_story(1)
    limit = NOW - timedelta(days=30)
    expired = [limit - timedelta(seconds=seconds) for seconds in (1, 2, 3)]
    for received_at in (*expired, limit, NOW):
        make_row(reader, story, received_at=received_at)
        for surface in ("HOME_FEED", "FOR_YOU_FEED"):
            make_impression(reader, story, surface=surface, received_at=received_at)

    monkeypatch.setattr(tasks, "PRUNE_BATCH_SIZE", 2)
    monkeypatch.setattr(tasks, "PRUNE_MAX_BATCHES", 1)
    assert tasks.prune_reading_events() == {"eligible": 3, "deleted": 2}
    assert tasks.prune_reading_events() == {"eligible": 1, "deleted": 1}
    assert tasks.prune_reading_events() == {"eligible": 0, "deleted": 0}
    assert ReadingEvent.objects.count() == 2
    monkeypatch.setattr(tasks, "PRUNE_MAX_BATCHES", 100)
    assert tasks.prune_feed_impressions() == {"eligible": 6, "deleted": 6}
    assert FeedImpression.objects.count() == 4


# --- logs and migration --------------------------------------------------------------


def test_logs_carry_outcomes_and_counts_only(make_story, reader):
    story, _ = make_story(1)
    accepted = event(story.pk)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    pulso = logging.getLogger("pulso")
    handler.setFormatter(next(h.formatter for h in pulso.handlers if h.formatter))
    pulso.addHandler(handler)
    try:
        post(reader, accepted, accepted, event(999_999_999))
        post(reader, event(story.pk, seconds=1))
        post(make_reader("paused", state="PAUSED", paused_at=NOW), event(story.pk))
        tasks.prune_reading_events()
    finally:
        pulso.removeHandler(handler)
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    batches = [line for line in lines if line.get("operation") == "reading_event_batch"]
    assert [line["outcome"] for line in batches] == [
        "processed",
        "invalid",
        "personalization_paused",
    ]
    counted = ("count", "accepted_count", "duplicate_count", "conflict_count", "rejected_count")
    assert [batches[0][name] for name in counted] == [3, 1, 1, 0, 1]
    assert any(line.get("operation") == "reading_event_prune" for line in lines)
    for secret in (accepted["event_id"], SESSION, "999999999", "STORY_OPENED"):
        assert secret not in stream.getvalue()


def test_migration_keeps_existing_impressions(make_story, reader):
    story, _ = make_story(1)
    make_impression(reader, story, surface="HOME_FEED")
    before = list(FeedImpression.objects.values())
    leaf = MigrationExecutor(connection).loader.graph.leaf_nodes("reading")
    try:
        MigrationExecutor(connection).migrate([("reading", "0002_feedimpression")])
        assert ReadingEvent._meta.db_table not in connection.introspection.table_names()
        assert list(FeedImpression.objects.values()) == before
    finally:
        MigrationExecutor(connection).migrate(leaf)
    assert list(FeedImpression.objects.values()) == before
    assert not ReadingEvent.objects.exists()
