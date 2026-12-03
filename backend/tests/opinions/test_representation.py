import json

import pytest
from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from news.models import Story
from opinions.application.representation import represent, unrepresent
from opinions.models import Opinion, Position, PositionEvent, Representation
from opinions.views import DiscussionWriteThrottle

from .test_discussion_api import story_url, without_viewer
from .test_discussion_read import create_opinion
from .test_participation_api import FIXTURES, edit, make_client, publish
from .test_replies_concurrency import race

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def reset_mark_throttle():
    cache.clear()
    yield
    cache.clear()


def target(opinion):
    return f"/api/opinions/{opinion.pk}/represents-me"


def put(client, opinion, data=None):
    return client.put(target(opinion), {} if data is None else data, "application/json")


def test_contract_and_repeat_preserve_revision_and_created_at(make_story):
    story, _ = make_story(91)
    author, _ = make_client("writer")
    reader, client = make_client("reader")
    opinion = create_opinion(story, author)
    expected = json.loads((FIXTURES / "represents-me.json").read_text())
    before = put(client, opinion)
    assert (before.status_code, before["Cache-Control"]) == (200, "private, no-store")
    assert before.json() == expected | {"opinion_id": str(opinion.pk)}
    original = Representation.objects.get()
    created_at = original.created_at
    again = put(client, opinion)
    assert again.status_code == 200 and again.json() == before.json()
    assert Representation.objects.count() == 1
    same = Representation.objects.get(opinion=opinion, user=reader)
    assert (same.pk, same.opinion_revision, same.created_at) == (original.pk, 1, created_at)
    for _ in range(2):
        cleared = client.delete(target(opinion))
        assert cleared.status_code == 200
        assert cleared.json() == {
            "opinion_id": str(opinion.pk),
            "represents_me": False,
            "represents_count": 0,
        }
    assert not Representation.objects.exists()


def test_service_preserves_creation_time_and_uses_count_in_atomic_block(make_story):
    story, _ = make_story(92)
    author, _ = make_client("author")
    viewer, _ = make_client("reader")
    another, _ = make_client("another-reader")
    opinion = create_opinion(story, author)

    def run():
        return represent(opinion_id=opinion.pk, viewer_id=viewer.pk)

    assert run().changed
    created_at = Representation.objects.get().created_at
    with CaptureQueriesContext(connection) as small:
        assert run().represents_count == 1
    Representation.objects.create(opinion=opinion, user=another, opinion_revision=1)
    with CaptureQueriesContext(connection) as larger:
        result = run()
    assert not result.changed and result.represents_count == 2
    assert len(small) == len(larger) <= 12
    assert any("COUNT(" in q["sql"] for q in larger)
    assert Representation.objects.get(user=viewer).created_at == created_at
    assert unrepresent(opinion_id=opinion.pk, viewer_id=viewer.pk).represents_count == 1


def test_concurrent_put_has_one_row_and_two_confirmations(make_story):
    story, _ = make_story(93)
    author, _ = make_client("writer")
    viewer, client = make_client("reader")
    # A distinct client but the same account on both database connections.
    other_client = Client(HTTP_AUTHORIZATION=client.defaults["HTTP_AUTHORIZATION"])
    opinion = create_opinion(story, author)
    both = race(lambda: put(client, opinion), lambda: put(other_client, opinion))
    assert [response.status_code for response in both] == [200, 200]
    assert [response.json()["represents_count"] for response in both] == [1, 1]
    assert Representation.objects.get().user_id == viewer.pk


def test_state_rules_and_clear_on_removed_or_archived(make_story):
    story, _ = make_story(94)
    author, author_client = make_client("writer")
    reader, client = make_client("reader")
    opinion = create_opinion(story, author)
    assert put(author_client, opinion).json()["code"] == "own_opinion"
    assert put(client, opinion).status_code == 200
    Opinion.objects.filter(pk=opinion.pk).update(state="REMOVED")
    assert put(client, opinion).json()["code"] == "opinion_not_open"
    assert client.delete(target(opinion)).status_code == 200
    assert not Representation.objects.filter(user=reader).exists()
    Opinion.objects.filter(pk=opinion.pk).update(state="PUBLISHED")
    assert put(client, opinion).status_code == 200
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    assert put(client, opinion).status_code == 410
    cleared = client.delete(target(opinion))
    assert cleared.status_code == 200 and cleared.json()["represents_count"] == 0


def test_edit_stales_mark_and_remove_add_selects_new_revision(make_story):
    story, _ = make_story(95)
    _, author = make_client("writer")
    reader, client = make_client("reader")
    opinion = Opinion.objects.get(pk=publish(author, story).json()["id"])
    assert put(client, opinion).status_code == 200
    assert edit(author, f"/api/opinions/{opinion.pk}", body="A material edit.").status_code == 200
    mark = Representation.objects.get(user=reader)
    assert mark.opinion_revision == 1
    assert put(client, opinion).status_code == 200
    assert Representation.objects.get(user=reader).opinion_revision == 1

    def view_state():
        return client.get(story_url(story)).json()["results"][0]["viewer"]

    assert view_state()["represents_me_outdated"] is True
    assert client.delete(target(opinion)).status_code == 200
    assert put(client, opinion).status_code == 200
    assert Representation.objects.get(user=reader).opinion_revision == 2
    assert view_state()["represents_me_outdated"] is False


def test_marks_do_not_change_positions_order_or_reveal_who_marked(make_story):
    story, _ = make_story(96)
    viewer, client = make_client("private-reader")
    first, _ = make_client("first-author")
    second, second_client = make_client("second-author")
    assert publish(client, story, value="SUPPORT").status_code == 201
    old = create_opinion(story, first, position="OPPOSE")
    newer = create_opinion(story, second, position="PARTIAL")
    before = [r["id"] for r in client.get(story_url(story)).json()["results"]]
    positions = list(Position.objects.order_by("pk").values())
    events = list(PositionEvent.objects.order_by("pk").values())
    for opinion in (old, newer):
        assert put(client, opinion).status_code == 200
    assert list(Position.objects.order_by("pk").values()) == positions
    assert list(PositionEvent.objects.order_by("pk").values()) == events
    a, b = client.get(story_url(story)).json(), second_client.get(story_url(story)).json()
    assert [r["id"] for r in a["results"]] == before
    assert without_viewer(a) == without_viewer(b)
    assert "private-reader" not in json.dumps(a) and "user_id" not in json.dumps(a)
    assert all(row["viewer"]["represents_me"] is False for row in b["results"])


def test_put_delete_validation_auth_and_throttle(make_story, monkeypatch):
    story, _ = make_story(97)
    author, _ = make_client("author")
    _, client = make_client("reader")
    opinion = create_opinion(story, author)
    assert Client().put(target(opinion), {}, "application/json").status_code == 401
    assert put(client, opinion, {"user_id": 42}).status_code == 400
    assert client.put(target(opinion), b"", "application/json").status_code == 400
    assert client.put(target(opinion), b"x" * 16385, "application/json").status_code == 413
    assert (
        client.delete(target(opinion), data=b"{}", content_type="application/json").status_code
        == 400
    )
    assert client.delete("/api/opinions/999999999/represents-me").status_code == 404
    assert client.put("/api/replies/1/represents-me", {}, "application/json").status_code == 404
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["represents_me_writes"] == "300/hour"
    cache.clear()
    monkeypatch.setattr(
        DiscussionWriteThrottle, "THROTTLE_RATES", {"represents_me_writes": "2/hour"}
    )
    assert put(client, opinion).status_code == 200
    assert client.delete(target(opinion)).status_code == 200
    throttled = put(client, opinion)
    assert throttled.status_code == 429 and int(throttled["Retry-After"]) > 0
