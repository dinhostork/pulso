"""Reader controls (#131): preferences, areas, dismissals and reset."""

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
from django.db import connection, connections, transaction
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from news.models import Story
from opinions.models import Position
from reading.models import Bookmark, FeedImpression, ReadingEvent
from recommendation.application import preferences
from recommendation.domain.areas import InterestArea
from recommendation.models import (
    InterestProfile,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)
from recommendation.views import ControlWriteThrottle
from tests.recommendation.rows import make_entry, make_profile

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 22, 20, 3, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)
CONTRACT = Path(__file__).resolve().parents[3] / "docs/contracts/recommendation"
PREFERENCES = "/api/recommendation/preferences"
RESET = "/api/recommendation/reset"


def contract(name):
    return json.loads((CONTRACT / f"{name}.json").read_text())


def dismissal_url(story_id):
    return f"/api/recommendation/dismissals/{story_id}"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr("django.utils.timezone.now", lambda: state["now"])
    return state


@pytest.fixture(autouse=True)
def fresh_throttle_cache():
    cache.clear()
    yield
    cache.clear()


def make_reader(name="reader"):
    return get_user_model().objects.create_user(username=name)


def client_of(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def reader():
    return make_reader()


@pytest.fixture
def client(reader):
    return client_of(reader)


def patch(client, **body):
    return client.patch(PREFERENCES, body, format="json")


def rows(model):
    return list(model.objects.order_by("pk").values())


# --- preferences ---------------------------------------------------------------------


def test_a_new_account_reads_the_defaults_and_a_read_writes_nothing(client):
    with CaptureQueriesContext(connection) as captured:
        response = client.get(PREFERENCES)
    assert (response.status_code, response.json()) == (200, contract("preferences-default"))
    assert response["Cache-Control"] == "private, no-store"
    assert len(captured) == 2
    assert not RecommendationPreference.objects.exists()


def test_the_contract_update_is_stored_and_a_replay_changes_nothing(client, clock):
    example = contract("preferences")
    response = patch(client, **example["request"])
    assert (response.status_code, response.json()) == (200, example["response"])
    before = rows(RecommendationPreference), rows(InterestSelection)
    clock["now"] = LATER
    assert patch(client, **example["request"]).json() == example["response"]
    assert (rows(RecommendationPreference), rows(InterestSelection)) == before


def test_pausing_keeps_its_first_time_and_resuming_clears_it(client, reader, clock):
    patch(client, areas=["HEALTH", "TECHNOLOGY"], notice_version=1)
    response = patch(client, state="PAUSED")
    assert response.json() == contract("preferences-paused")
    clock["now"] = LATER
    patch(client, state="PAUSED")
    preference = RecommendationPreference.objects.get(user=reader)
    assert preference.paused_at == NOW
    assert patch(client, state="ACTIVE").json() == contract("preferences")["response"]
    preference.refresh_from_db()
    assert preference.paused_at is None


def test_areas_replace_the_whole_set_in_the_fixed_order(client):
    patch(client, areas=["CULTURE_SPORT", "HEALTH"])
    kept = InterestSelection.objects.get(area="HEALTH").pk
    response = patch(client, areas=["HEALTH", "WORLD_POLITICS"])
    assert response.json()["areas"] == ["WORLD_POLITICS", "HEALTH"]
    assert InterestSelection.objects.get(area="HEALTH").pk == kept
    assert patch(client, areas=[]).json()["areas"] == []


def test_a_new_notice_version_must_be_seen_again(client, reader, settings):
    patch(client, notice_version=1)
    settings.RECOMMENDATION_NOTICE_VERSION = 2
    body = client.get(PREFERENCES).json()
    assert (body["notice_version"], body["notice_seen"]) == (2, False)
    assert patch(client, notice_version=1).status_code == 400
    assert patch(client, notice_version=2).json()["notice_seen"] is True


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({}, "body"),
        ({"paused": True}, "paused"),
        ({"state": "RESET"}, "state"),
        ({"state": None}, "state"),
        ({"areas": ["GOSSIP"]}, "areas"),
        ({"areas": [["HEALTH"]]}, "areas"),
        ({"areas": ["HEALTH", "HEALTH"]}, "areas"),
        ({"areas": "HEALTH"}, "areas"),
        ({"areas": None}, "areas"),
        ({"notice_version": 2}, "notice_version"),
        ({"notice_version": True}, "notice_version"),
        ({"notice_version": "1"}, "notice_version"),
    ],
)
def test_an_invalid_update_changes_nothing(client, body, field):
    valid = {"state": "PAUSED"} if field not in ("body", "state") else {}
    response = patch(client, **valid, **body)
    assert (response.status_code, response.json()["code"]) == (400, "validation_error")
    assert list(response.json()["fields"]) == [field]
    assert not RecommendationPreference.objects.exists()


def test_the_unknown_area_error_is_the_documented_one(client):
    example = next(
        item
        for item in contract("errors")["examples"]
        if item["body"]["code"] == "validation_error"
    )
    response = patch(client, areas=["GOSSIP"])
    assert (response.status_code, response.json()) == (example["status"], example["body"])


# --- dismissals ----------------------------------------------------------------------


def test_a_dismissal_keeps_its_first_time_and_can_be_undone(client, make_story, clock):
    story, _ = make_story(1)
    expected = contract("dismissal") | {"story_id": str(story.pk)}
    response = client.put(dismissal_url(story.pk))
    assert (response.status_code, response.json()) == (200, expected)
    clock["now"] = LATER
    assert client.put(dismissal_url(story.pk)).json() == expected
    assert StoryDismissal.objects.count() == 1
    for _ in range(2):
        response = client.delete(dismissal_url(story.pk))
        assert (response.status_code, response.content) == (204, b"")
    assert not StoryDismissal.objects.exists()


def test_an_expired_dismissal_starts_again(client, make_story, clock):
    story, _ = make_story(1)
    client.put(dismissal_url(story.pk))
    for age, renewed in ((timedelta(days=90), False), (timedelta(days=90, seconds=1), True)):
        StoryDismissal.objects.update(created_at=NOW - age)
        client.put(dismissal_url(story.pk))
        assert (StoryDismissal.objects.get().created_at == NOW) is renewed


def test_an_archived_story_can_be_dismissed_and_an_unknown_one_cannot(client, make_story):
    archived, _ = make_story(1, status=Story.Status.ARCHIVED)
    missing = client.put(dismissal_url(999_999))
    example = next(
        item for item in contract("errors")["examples"] if item["body"]["code"] == "story_not_found"
    )
    assert (missing.status_code, missing.json()) == (example["status"], example["body"])
    assert not RecommendationPreference.objects.exists()
    assert client.put(dismissal_url(archived.pk)).status_code == 200


# --- reset ---------------------------------------------------------------------------


def make_everything(user, story):
    """Every signal the account can have, all from before a reset."""

    reported = {"policy_version": 1, "occurred_at": NOW, "received_at": NOW}
    InterestSelection.objects.create(user=user, area="HEALTH")
    StoryDismissal.objects.create(user=user, story=story)
    profile = make_profile(user)
    make_entry(profile, area="HEALTH")
    make_entry(profile, story=story)
    ReadingEvent.objects.create(
        user=user,
        story=story,
        event_id=uuid.uuid4(),
        reading_session_id=uuid.uuid4(),
        kind="STORY_OPENED",
        **reported,
    )
    for surface in ("HOME_FEED", "FOR_YOU_FEED"):
        FeedImpression.objects.create(
            user=user,
            story=story,
            original_story_id=story.pk,
            event_id=uuid.uuid4(),
            feed_session_id=uuid.uuid4(),
            position=0,
            surface=surface,
            **reported,
        )
    Bookmark.objects.create(user=user, story=story)
    Position.objects.create(
        user=user, story=story, value="SUPPORT", state="ACTIVE", declared_at=NOW, changed_at=NOW
    )


SIGNALS = (InterestSelection, StoryDismissal, InterestProfile, ReadingEvent)


def test_reset_deletes_one_accounts_signals_and_keeps_the_rest(client, reader, make_story, clock):
    story, _ = make_story(1)
    other = make_reader("other")
    patch(client, state="PAUSED", notice_version=1)
    for user in (reader, other):
        make_everything(user, story)
    before = RecommendationPreference.objects.filter(user=reader).values().get()

    clock["now"] = LATER
    response = client.post(RESET)
    assert (response.status_code, response.json()) == (
        200,
        contract("preferences-paused") | {"areas": []},
    )
    after = RecommendationPreference.objects.filter(user=reader).values().get()
    assert after == before | {"signals_since": LATER}
    for model in SIGNALS:
        assert list(model.objects.values_list("user_id", flat=True)) == [other.pk]
    assert set(FeedImpression.objects.values_list("user_id", "surface")) == {
        (reader.pk, "HOME_FEED"),
        (other.pk, "HOME_FEED"),
        (other.pk, "FOR_YOU_FEED"),
    }
    assert Bookmark.objects.count() == Position.objects.count() == 2
    assert client.post(RESET).json() == response.json()


def test_a_failed_reset_deletes_nothing(client, reader, make_story, monkeypatch):
    story, _ = make_story(1)
    make_everything(reader, story)

    def fail(user_id):
        raise RuntimeError

    monkeypatch.setattr(preferences, "erase_reading_history", fail)
    with pytest.raises(RuntimeError):
        client.post(RESET)
    assert all(model.objects.count() == 1 for model in SIGNALS)
    assert not RecommendationPreference.objects.exists()


# --- isolation, concurrency and transport --------------------------------------------


def test_one_account_never_reads_or_changes_another(client, make_story):
    story, _ = make_story(1)
    patch(client, state="PAUSED", areas=["HEALTH"], notice_version=1)
    client.put(dismissal_url(story.pk))
    before = rows(RecommendationPreference), rows(InterestSelection), rows(StoryDismissal)

    other = client_of(make_reader("other"))
    assert other.get(PREFERENCES).json() == contract("preferences-default")
    other.delete(dismissal_url(story.pk))
    other.post(RESET)
    after = rows(RecommendationPreference)[:1], rows(InterestSelection), rows(StoryDismissal)
    assert after == before


def while_locked(reader, request, change):
    """Run `request` against a held preference lock; `change` commits before it continues."""

    pid = Queue()

    def run():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            return request()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            preferences.lock_preference(reader.pk)
            future = pool.submit(run)
            waiting, deadline = pid.get(timeout=5), monotonic() + 5
            with connection.cursor() as cursor:
                while True:
                    cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [waiting])
                    if cursor.fetchone()[0]:
                        break
                    assert not future.done() and monotonic() < deadline
                    sleep(0.01)
            change()
        return future.result(timeout=8)


def test_reset_waits_for_an_event_in_flight_and_deletes_it(client, reader, make_story):
    story, _ = make_story(1)
    patch(client, notice_version=1)

    def store():
        ReadingEvent.objects.create(
            user=reader,
            story=story,
            event_id=uuid.uuid4(),
            reading_session_id=uuid.uuid4(),
            kind="STORY_OPENED",
            policy_version=1,
            occurred_at=NOW,
            received_at=NOW,
        )

    assert while_locked(reader, lambda: client.post(RESET), store).status_code == 200
    assert not ReadingEvent.objects.exists()


def test_an_event_in_flight_during_a_pause_is_refused(client, reader, make_story):
    story, _ = make_story(1)
    patch(client, notice_version=1)
    event = {
        "event_id": str(uuid.uuid4()),
        "kind": "STORY_OPENED",
        "story_id": str(story.pk),
        "reading_session_id": str(uuid.uuid4()),
        "duration_bucket": None,
        "article_id": None,
        "policy_version": 1,
        "occurred_at": NOW.isoformat(),
    }
    response = while_locked(
        reader,
        lambda: client.post("/api/reading-events", {"events": [event]}, format="json"),
        lambda: preferences.update_preferences(reader.pk, state=preferences.PreferenceState.PAUSED),
    )
    assert (response.status_code, response.json()["code"]) == (409, "personalization_paused")
    assert not ReadingEvent.objects.exists()


def test_two_first_writes_create_one_row(client, reader):
    # The first control creates the row and holds it; the second waits, then updates it.
    response = while_locked(
        reader,
        lambda: patch(client, areas=["HEALTH"]),
        lambda: preferences.update_preferences(reader.pk, acknowledge_notice=True),
    )
    assert response.json()["areas"] == ["HEALTH"]
    assert response.json()["notice_seen"] is True
    assert RecommendationPreference.objects.count() == 1


def test_every_control_costs_a_fixed_number_of_statements(client, reader, make_story):
    """Measured counts, each including its transaction; the ceiling is two more."""

    stories = [make_story(number)[0] for number in range(1, 6)]
    patch(client, notice_version=1)
    for story in stories:
        client.put(dismissal_url(story.pk))
    every = [area.value for area in InterestArea]
    url = dismissal_url(stories[0].pk)
    for expected, request in (
        (2, lambda: client.get(PREFERENCES)),
        (7, lambda: patch(client, state="PAUSED", areas=every)),
        (5, lambda: client.put(url)),
        (3, lambda: client.delete(url)),
        (11, lambda: client.post(RESET)),
    ):
        with CaptureQueriesContext(connection) as captured:
            assert request().status_code in (200, 204)
        assert len(captured) <= expected + 2


def test_transport_rules(client, make_story):
    story, _ = make_story(1)
    url = dismissal_url(story.pk)
    for request, target in (
        (client.get, PREFERENCES),
        (client.patch, PREFERENCES),
        (client.post, RESET),
        (client.put, url),
        (client.delete, url),
    ):
        assert request(f"{target}?user_id=2").json()["fields"] == {"user_id": ["Unknown field."]}
    for request, target in ((client.post, RESET), (client.put, url), (client.delete, url)):
        assert request(target, {"user_id": "2"}, format="json").status_code == 400
        assert request(target, {}, format="json").status_code in (200, 204)
    for bad in ("0", "01", "abc", str(2**63)):
        assert client.put(dismissal_url(bad)).status_code == 400
        assert client.delete(dismissal_url(bad)).status_code == 400
    padded = json.dumps({"state": "PAUSED"}) + " " * 16 * 1024
    response = client.patch(PREFERENCES, padded, content_type="application/json")
    assert (response.status_code, response.json()["code"]) == (413, "request_too_large")
    anonymous = APIClient()
    assert anonymous.get(PREFERENCES).status_code == 401
    assert anonymous.post(RESET).status_code == 401
    assert anonymous.put(url).status_code == 401


def test_writes_are_throttled_per_account_and_reads_are_not(client, monkeypatch):
    assert ControlWriteThrottle().get_rate() == "60/min"
    monkeypatch.setattr(ControlWriteThrottle, "rate", "1/min", raising=False)
    assert patch(client, areas=[]).status_code == 200
    limited = client.post(RESET)
    assert (limited.status_code, limited.json()["code"]) == (429, "rate_limited")
    assert client.get(PREFERENCES).status_code == 200
    assert client_of(make_reader("other")).post(RESET).status_code == 200


def test_logs_carry_the_operation_outcome_and_duration_only(client, reader, make_story):
    story, _ = make_story(1)
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    logger = logging.getLogger("pulso.recommendation.controls")
    logger.addHandler(handler)
    stream = io.StringIO()
    text = logging.StreamHandler(stream)
    pulso = logging.getLogger("pulso")
    text.setFormatter(next(h.formatter for h in pulso.handlers if h.formatter))
    pulso.addHandler(text)
    try:
        client.get(PREFERENCES)
        patch(client, areas=["HEALTH"])
        patch(client, areas=["GOSSIP"])
        client.put(dismissal_url(story.pk))
        client.put(dismissal_url(987_654_321))
        client.delete(dismissal_url(story.pk))
        client.post(RESET)
    finally:
        logger.removeHandler(handler)
        pulso.removeHandler(text)
    assert [(record.operation, record.outcome) for record in records] == [
        ("preferences_read", "success"),
        ("preferences_update", "success"),
        ("preferences_update", "validation_error"),
        ("story_dismiss", "success"),
        ("story_dismiss", "story_not_found"),
        ("story_dismiss_undo", "success"),
        ("recommendation_reset", "success"),
    ]
    for line in stream.getvalue().splitlines():
        assert not {"story_id", "user_id", "account_id", "areas"} & set(json.loads(line))
    for secret in ("HEALTH", "GOSSIP", "987654321"):
        assert secret not in stream.getvalue()
