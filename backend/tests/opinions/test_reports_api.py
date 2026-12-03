import json

import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client

from news.models import Story
from opinions.application.moderation import dismiss_reports
from opinions.models import ContentReport, Opinion, Position, PositionEvent
from opinions.views import DiscussionWriteThrottle

from .test_discussion_read import create_opinion, create_reply
from .test_participation_api import FIXTURES, edit, make_client, publish

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def reset_throttle():
    cache.clear()
    yield
    cache.clear()


def send_report(client, kind, target, reason="SPAM"):
    plural = "opinions" if kind == "opinion" else "replies"
    return client.put(f"/api/{plural}/{target.pk}/report", {"reason": reason}, "application/json")


def staff(username="operator"):
    user, _ = make_client(username)
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    return user


def test_report_contract_updates_reason_without_replacing_snapshot_or_reopening(make_story):
    story, _ = make_story(101)
    _, author = make_client("opinion-author")
    reporter, client = make_client("private-reporter")
    _, other = make_client("other")
    opinion = Opinion.objects.get(pk=publish(author, story, body="Original content.").json()["id"])
    position_before = list(Position.objects.values())
    events_before = list(PositionEvent.objects.values())
    expected = json.loads((FIXTURES / "report.json").read_text())
    result = send_report(client, "opinion", opinion)
    assert result.status_code == 200 and result["Cache-Control"] == "private, no-store"
    assert result.json() == expected | {"target": {"kind": "opinion", "id": str(opinion.pk)}}
    assert edit(author, f"/api/opinions/{opinion.pk}", body="Revised content.").status_code == 200
    assert send_report(client, "opinion", opinion, "HARASSMENT").json()["reason"] == "HARASSMENT"
    stored = ContentReport.objects.get()
    assert stored.reporter_id == reporter.pk
    assert (stored.reason, stored.target_revision, stored.body_snapshot) == (
        "HARASSMENT",
        1,
        "Original content.",
    )
    page = f"/api/stories/{story.pk}/opinions"
    for viewer, expected_reported in [(client, True), (author, False), (other, False)]:
        row = viewer.get(page).json()["results"][0]
        assert row["viewer"]["reported"] is expected_reported
        assert all(
            key not in json.dumps(row)
            for key in ("private-reporter", "HARASSMENT", "body_snapshot")
        )
    assert list(Position.objects.values()) == position_before
    assert list(PositionEvent.objects.values()) == events_before
    dismiss_reports(kind="opinion", target_id=opinion.pk, reason="OTHER", actor=staff())
    retry = send_report(client, "opinion", opinion, "SPAM")
    assert retry.status_code == 200 and retry.json()["reason"] == "HARASSMENT"
    stored.refresh_from_db()
    assert (stored.state, stored.resolution, stored.body_snapshot) == ("RESOLVED", "DISMISSED", "")
    assert ContentReport.objects.count() == 1


def test_reply_reporting_and_validation_throttle(make_story, monkeypatch):
    story, _ = make_story(102)
    owner, author = make_client("parent")
    responder, responder_client = make_client("responder")
    _, client = make_client("viewer")
    opinion = create_opinion(story, owner)
    reply = create_reply(opinion, responder, body="Reported reply text.")
    url = f"/api/replies/{reply.pk}/report"
    assert send_report(author, "opinion", opinion).json()["code"] == "own_content"
    assert send_report(responder_client, "reply", reply).json()["code"] == "own_content"
    assert Client().put(url, {"reason": "SPAM"}, "application/json").status_code == 401
    assert client.put(url, {"reason": "MISINFORMATION"}, "application/json").status_code == 400
    assert client.put(url, {"reason": "SPAM", "user_id": 42}, "application/json").status_code == 400
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["content_reports"] == "30/hour"
    cache.clear()
    monkeypatch.setattr(DiscussionWriteThrottle, "THROTTLE_RATES", {"content_reports": "2/hour"})
    response = send_report(client, "reply", reply)
    assert response.json() == {
        "target": {"kind": "reply", "id": str(reply.pk)},
        "reported": True,
        "reason": "SPAM",
    }
    assert send_report(client, "reply", reply).status_code == 200
    limited = send_report(client, "reply", reply)
    assert limited.status_code == 429 and limited["Retry-After"]
    stored = ContentReport.objects.get()
    assert (stored.reply_id, stored.opinion_id, stored.body_snapshot) == (
        reply.pk,
        None,
        "Reported reply text.",
    )
    assert client.get(f"/api/opinions/{opinion.pk}/replies").json()["results"][0]["viewer"][
        "reported"
    ]
    assert not responder_client.get(f"/api/opinions/{opinion.pk}/replies").json()["results"][0][
        "viewer"
    ]["reported"]


def test_report_archived_removed_and_unknown_targets(make_story):
    story, _ = make_story(103)
    author, _ = make_client("author")
    _, client = make_client("viewer")
    opinion = create_opinion(story, author, state="REMOVED")
    assert send_report(client, "opinion", opinion).json()["code"] == "content_not_open"
    responder, _ = make_client("reply")
    visible_reply = create_reply(opinion, responder)
    # The published Reply is still reportable beneath a tombstoned parent.
    assert send_report(client, "reply", visible_reply).status_code == 200
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    assert send_report(client, "reply", visible_reply).status_code == 410
    assert (
        client.put(
            "/api/replies/99999999/report", {"reason": "SPAM"}, "application/json"
        ).status_code
        == 404
    )
