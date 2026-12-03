import json
from uuid import uuid4

import pytest
from django.core.cache import cache

from news.models import Story
from opinions.models import Opinion, Position, PositionEvent, Reply

from .test_discussion_api import reply_url
from .test_discussion_read import create_opinion, create_reply
from .test_participation_api import FIXTURES, make_client, publish

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def reset_reply_throttle():
    cache.clear()
    yield
    cache.clear()


def post_reply(client, parent, *, key=None, body="A flat reply."):
    return client.post(
        reply_url(parent),
        {"body": body, "client_request_id": str(key or uuid4())},
        content_type="application/json",
    )


def patch_reply(client, url, *, body="A flat reply.", revision=1):
    return client.patch(
        url,
        {"body": body, "expected_revision": revision},
        content_type="application/json",
    )


def test_create_matches_contract_and_leaves_participation_unchanged(make_story):
    story, _ = make_story(82)
    _, opinion_author = make_client("opinion-author")
    author, client = make_client("private-reply-login", "Caio Vale")
    parent = Opinion.objects.get(pk=publish(opinion_author, story).json()["id"])
    before = list(Position.objects.order_by("id").values())
    assert len(before) == 1 and not Position.objects.filter(user=author).exists()
    key = uuid4()
    expected = json.loads((FIXTURES / "reply-page.json").read_text())["results"][0]
    created = post_reply(client, parent, key=key, body=expected["body"])
    assert created.status_code == 201
    assert created["Cache-Control"] == "private, no-store"
    row = created.json()
    assert row == expected | {
        "id": row["id"],
        "opinion_id": str(parent.pk),
        "created_at": row["created_at"],
        "viewer": {"is_author": True, "reported": False, "client_request_id": str(key)},
    }
    replay = post_reply(client, parent, key=key, body=expected["body"])
    assert replay.status_code == 200 and replay.json() == row and Reply.objects.count() == 1
    own = client.get(reply_url(parent)).json()["results"][0]
    public = opinion_author.get(reply_url(parent)).json()["results"][0]
    assert own["viewer"]["client_request_id"] == str(key)
    assert public["viewer"] == {"is_author": False, "reported": False}
    assert {k: v for k, v in public.items() if k != "viewer"} == {
        k: v for k, v in own.items() if k != "viewer"
    }
    assert opinion_author.get(f"/api/opinions/{parent.pk}").json()["reply_count"] == 1
    assert post_reply(opinion_author, parent).status_code == 201
    assert opinion_author.get(f"/api/opinions/{parent.pk}").json()["reply_count"] == 2
    assert list(Position.objects.order_by("id").values()) == before
    assert PositionEvent.objects.count() == 1


def test_reply_edit_delete_visibility_and_author_controls(make_story):
    story, _ = make_story(83)
    owner, reader = make_client("first-author")
    reply_author, client = make_client("reply-editor")
    parent = create_opinion(story, owner)
    created = post_reply(client, parent)
    url = f"/api/replies/{created.json()['id']}"
    removed = create_reply(parent, reply_author, state="REMOVED")
    assert patch_reply(reader, url).status_code == reader.delete(url).status_code == 403
    assert reader.post(f"{url}/replies", {}, "application/json").status_code == 404
    assert patch_reply(client, url, body="  A flat reply. ", revision=50).json()["revision"] == 1
    edited = patch_reply(client, url, body="Changed.")
    assert edited.status_code == 200 and edited.json()["revision"] == 2
    assert patch_reply(client, url, body="Stale edit.").json()["code"] == "revision_conflict"
    assert patch_reply(client, f"/api/replies/{removed.pk}").json()["code"] == "reply_not_open"
    assert len(reader.get(reply_url(parent)).json()["results"]) == 1
    assert reader.get(f"/api/opinions/{parent.pk}").json()["reply_count"] == 1
    assert client.delete(url).status_code == client.delete(url).status_code == 204
    assert reader.get(reply_url(parent)).json()["results"] == []
    assert reader.get(f"/api/opinions/{parent.pk}").json()["reply_count"] == 0
    assert Reply.objects.get(pk=created.json()["id"]).body == ""


def test_body_errors_display_name_and_shared_write_quota(make_story):
    story, _ = make_story(84)
    owner, _ = make_client("opinion-owner")
    _, client = make_client("reply-writer")
    _, no_name = make_client("hidden-reader", None)
    parent = create_opinion(story, owner)
    assert post_reply(no_name, parent).json()["code"] == "display_name_required"
    invalid = post_reply(client, parent, body="bad\x00text")
    assert invalid.status_code == 400 and "body" in invalid.json()["fields"]
    assert client.post(reply_url(parent), b"x" * 16385, "application/json").status_code == 413
    assert (
        client.post(reply_url(parent), {"position": "SUPPORT"}, "application/json").status_code
        == 400
    )
    created = post_reply(client, parent)
    assert created.status_code == 201
    url = f"/api/replies/{created.json()['id']}"
    for _ in range(56):
        assert patch_reply(client, url).status_code == 200
    throttled = client.delete(url)
    assert throttled.status_code == 429 and int(throttled["Retry-After"]) > 0
    assert client.get(reply_url(parent)).status_code == 200


def test_archive_and_parent_state_errors(make_story):
    story, _ = make_story(85)
    owner, _ = make_client("parent-owner")
    _, client = make_client("test-reader")
    parent = create_opinion(story, owner)
    removed = create_opinion(story, make_client("moderated-owner")[0], state="REMOVED")
    assert post_reply(client, removed).json()["code"] == "opinion_not_open"
    created = post_reply(client, parent)
    assert created.status_code == 201
    url = f"/api/replies/{created.json()['id']}"
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    assert post_reply(client, parent).status_code == patch_reply(client, url).status_code == 410
    assert client.delete(url).status_code == 204
