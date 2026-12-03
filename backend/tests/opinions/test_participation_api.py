import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken

from news.models import Story
from opinions.models import (
    ContentReport,
    ModerationAction,
    Opinion,
    Position,
    PositionEvent,
    Reply,
    Representation,
)

pytestmark = pytest.mark.django_db
FIXTURES = Path(__file__).resolve().parents[3] / "docs/contracts/opinion-core"


def make_client(username, name="Ana Luz"):
    user = get_user_model().objects.create_user(username=username, display_name=name)
    return user, Client(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")


def publish(client, story, request_id=None, *, value="SUPPORT", body="Good proposal."):
    return client.post(
        f"/api/stories/{story.pk}/opinions",
        {"client_request_id": str(request_id or uuid4()), "position": value, "body": body},
        content_type="application/json",
    )


def edit(client, url, *, value="SUPPORT", body="Good proposal.", revision=1):
    return client.patch(
        url,
        {"position": value, "body": body, "expected_revision": revision},
        content_type="application/json",
    )


@pytest.fixture(autouse=True)
def reset_profile_throttle():
    cache.clear()
    yield
    cache.clear()


def test_publish_replay_edit_and_withdrawal(make_story):
    story, _ = make_story(41)
    another_story, _ = make_story(42)
    user, client = make_client("private-login")
    request_id = uuid4()
    created = publish(client, story, request_id)
    assert created.status_code == 201
    assert created["Cache-Control"] == "private, no-store"
    oid = created.json()["id"]
    url = f"/api/opinions/{oid}"
    assert publish(client, story, request_id).json()["id"] == oid
    assert (
        publish(client, story, request_id, body="Other text").json()["code"]
        == "idempotency_conflict"
    )
    assert publish(client, another_story, request_id).json()["code"] == "idempotency_conflict"
    assert Position.objects.count() == Opinion.objects.count() == PositionEvent.objects.count() == 1
    assert publish(client, story).json()["code"] == "opinion_exists"
    assert edit(client, url, body="  Revised  ").json()["revision"] == 2
    assert PositionEvent.objects.count() == 1
    assert edit(client, url, body="Revised", revision=1).json()["revision"] == 2
    assert (
        edit(client, url, body="Revised", value="OPPOSE", revision=1).json()["code"]
        == "revision_conflict"
    )
    assert edit(client, url, body="Revised", value="OPPOSE", revision=2).json()["revision"] == 3
    assert publish(client, story, request_id).json()["position"] == "OPPOSE"
    assert Position.objects.get(user=user, story=story).value == "OPPOSE"
    assert client.delete(url).status_code == client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    replay = publish(client, story, request_id)
    assert replay.status_code == 200 and replay.json()["state"] == "DELETED"
    assert publish(client, story, value="UNDECIDED").status_code == 201
    position = Position.objects.get(user=user, story=story)
    assert (position.value, position.state) == ("UNDECIDED", "ACTIVE")
    assert list(PositionEvent.objects.order_by("pk").values_list("kind", flat=True)) == [
        "DECLARED",
        "CHANGED",
        "WITHDRAWN",
        "DECLARED",
    ]


def test_single_opinion_matches_contract_and_query_budget(make_story, django_assert_num_queries):
    story, _ = make_story(43)
    _, author = make_client("private-login")
    viewer, client = make_client("other", "Another")
    expected = json.loads((FIXTURES / "opinion.json").read_text())
    result = publish(author, story, value=expected["position"], body=expected["body"])
    assert result.status_code == 201
    oid = result.json()["id"]
    assert result.json() == expected | {
        "id": oid,
        "story_id": str(story.pk),
        "created_at": result.json()["created_at"],
        "reply_count": 0,
        "viewer": expected["viewer"] | {"is_author": True},
    }
    Opinion.objects.filter(pk=oid).update(created_at=datetime.fromisoformat(expected["created_at"]))
    Reply.objects.create(
        opinion_id=oid,
        author=viewer,
        body="Reply.",
        state="PUBLISHED",
        client_request_id=uuid4(),
        state_changed_at=timezone.now(),
    )
    with django_assert_num_queries(5):
        public = client.get(f"/api/opinions/{oid}")
    assert public.json() == expected | {"id": oid, "story_id": str(story.pk)}
    with django_assert_num_queries(6):
        participation = author.get(f"/api/stories/{story.pk}/participation")
    assert participation.json()["blocked_reason"] == "opinion_exists"


def test_erasure_removes_marks_and_only_open_report_snapshots(make_story):
    story, _ = make_story(44)
    _, owner = make_client("writer")
    viewer, _ = make_client("viewer")
    oid = publish(owner, story).json()["id"]
    Representation.objects.create(opinion_id=oid, user=viewer, opinion_revision=1)
    report = ContentReport.objects.create(
        opinion_id=oid,
        reporter=viewer,
        reason="SPAM",
        state="OPEN",
        target_revision=1,
        body_snapshot="Snapshot.",
    )
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    url = f"/api/opinions/{oid}"
    assert (
        owner.get(url).status_code
        == edit(owner, url).status_code
        == publish(owner, story).status_code
        == 410
    )
    state = owner.get(f"/api/stories/{story.pk}/participation").json()
    assert state["story_available"] is False and state["blocked_reason"] == "story_unavailable"
    assert owner.delete(url).status_code == owner.delete(url).status_code == 204
    got = Opinion.objects.get(pk=oid)
    assert (got.body, got.position, got.state) == ("", None, "DELETED")
    assert Position.objects.get().state == "WITHDRAWN"
    assert not Representation.objects.exists()
    report.refresh_from_db()
    assert (report.state, report.resolution, report.body_snapshot) == (
        "RESOLVED",
        "CONTENT_DELETED",
        "",
    )


def test_removed_text_and_moderation_are_owner_only(make_story):
    story, _ = make_story(45)
    _, owner = make_client("writer")
    viewer, client = make_client("viewer")
    oid = publish(owner, story).json()["id"]
    Reply.objects.create(
        opinion_id=oid,
        author=viewer,
        body="Reply.",
        state="PUBLISHED",
        client_request_id=uuid4(),
        state_changed_at=timezone.now(),
    )
    Opinion.objects.filter(pk=oid).update(state="REMOVED")
    Position.objects.update(state="SUSPENDED")
    removal = ModerationAction.objects.create(
        opinion_id=oid, action="REMOVE", reason="SPAM", actor_label="operator"
    )
    url = f"/api/opinions/{oid}"
    assert edit(owner, url).json()["code"] == "opinion_not_open"
    public = client.get(url).json()
    assert public["reply_count"] == 1
    assert all(
        public[key] is None
        for key in ("body", "position", "author", "revision", "represents_count")
    )
    assert "moderation" not in public
    part = f"/api/stories/{story.pk}/participation"
    assert client.get(part).json()["opinion"] is None
    private = owner.get(part).json()
    assert private["blocked_reason"] == "opinion_removed" and private["position"] == "SUPPORT"
    assert private["opinion"]["body"] == "Good proposal."
    assert private["opinion"]["moderation"] == {
        "reason": "SPAM",
        "removed_at": removal.created_at.isoformat().replace("+00:00", "Z"),
    }
    assert owner.delete(url).status_code == 204
    assert client.get(url).json()["state"] == "DELETED"


def test_auth_validation_write_throttle_and_display_name(make_story):
    story, _ = make_story(46)
    _, anonymous_name = make_client("no-display-name", None)
    assert publish(anonymous_name, story).json()["code"] == "display_name_required"
    assert (
        anonymous_name.get(f"/api/stories/{story.pk}/participation").json()["blocked_reason"]
        == "display_name_required"
    )
    assert not Position.objects.exists()
    _, owner = make_client("owner")
    _, other = make_client("other")
    oid = publish(owner, story).json()["id"]
    url = f"/api/opinions/{oid}"
    assert Client().get(url).status_code == 401
    assert edit(other, url).status_code == other.delete(url).status_code == 403
    assert Opinion.objects.get(pk=oid).body == "Good proposal."
    assert owner.get("/api/opinions/01").status_code == 404
    assert owner.patch(url, {"user_id": 42}, "application/json").status_code == 400
    assert owner.patch(url, b"x" * 16385, "application/json").status_code == 413
    assert owner.delete(url, data=b"{}", content_type="application/json").status_code == 400
    for _ in range(26):
        assert edit(owner, url).status_code == 200
    limited = edit(owner, url)
    assert limited.status_code == 429
    assert limited["Retry-After"]
    assert owner.get(url).status_code == 200
