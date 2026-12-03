from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import pytest
from django.db import connection, connections, transaction

from accounts.application.deletion import delete_account, preview_account_deletion
from opinions.application.erasure import erase_discussion_participation
from opinions.application.moderation import remove_content, reset_author_display_name
from opinions.application.participation import ParticipationError, publish_opinion
from opinions.models import (
    ContentReport,
    ModerationAction,
    Opinion,
    Position,
    PositionEvent,
    Representation,
)

from .test_discussion_read import create_reply
from .test_participation_api import make_client, publish
from .test_reports_api import send_report, staff

pytestmark = pytest.mark.django_db(transaction=True)


def test_erases_published_and_removed_content_but_preserves_other_authors(make_story):
    story, _ = make_story(301)
    second, _ = make_story(302)
    owner, author = make_client("erase-owner")
    survivor, reader = make_client("erase-survivor")
    operator = staff()
    kept = Opinion.objects.get(pk=publish(author, story).json()["id"])
    hidden = Opinion.objects.get(pk=publish(author, second).json()["id"])
    other = Opinion.objects.get(pk=publish(reader, story).json()["id"])
    surviving_reply = create_reply(kept, survivor, body="Keep this answer.")
    own_reply = create_reply(other, owner, body="Erase this answer.")
    removed_reply = create_reply(other, owner, body="Erase this hidden answer.")

    assert send_report(reader, "opinion", kept).status_code == 200
    assert send_report(reader, "reply", own_reply).status_code == 200
    assert send_report(author, "opinion", other).status_code == 200
    Representation.objects.create(opinion=other, user=owner, opinion_revision=1)
    Representation.objects.create(opinion=kept, user=survivor, opinion_revision=1)
    assert reader.get(f"/api/opinions/{other.pk}").json()["represents_count"] == 1
    remove_content(kind="opinion", target_id=hidden.pk, reason="OTHER", actor=operator)
    remove_content(kind="reply", target_id=removed_reply.pk, reason="OTHER", actor=operator)

    owner.is_staff = True
    owner.save(update_fields=["is_staff"])
    reset_author_display_name(user=survivor, actor=owner)
    reset_author_display_name(user=owner, actor=operator)
    account_audit = ModerationAction.objects.get(actor=owner)
    owned_events = PositionEvent.objects.filter(position__user=owner)
    owned_event_ids = list(owned_events.values_list("pk", flat=True))
    assert owned_event_ids

    preview = preview_account_deletion(owner)
    assert preview.discussion.representations == 2
    result = delete_account(owner)
    assert result == preview

    assert not type(owner).objects.filter(pk=owner.pk).exists()
    assert (result.discussion.opinions, result.discussion.replies) == (2, 2)
    assert result.discussion.positions == 2
    for opinion in (kept, hidden):
        opinion.refresh_from_db()
        assert (opinion.state, opinion.body, opinion.author_id, opinion.position) == (
            "DELETED",
            "",
            None,
            None,
        )
    for reply in (own_reply, removed_reply):
        reply.refresh_from_db()
        assert (reply.state, reply.body, reply.author_id) == ("DELETED", "", None)
    surviving_reply.refresh_from_db()
    assert (surviving_reply.state, surviving_reply.body, surviving_reply.author_id) == (
        "PUBLISHED",
        "Keep this answer.",
        survivor.pk,
    )
    assert [
        item["id"] for item in reader.get(f"/api/opinions/{kept.pk}/replies").json()["results"]
    ] == [str(surviving_reply.pk)]
    assert reader.get(f"/api/opinions/{other.pk}/replies").json()["results"] == []
    assert reader.get(f"/api/stories/{second.pk}/opinions").json()["results"] == []
    assert {
        item["id"]: item["state"]
        for item in reader.get(f"/api/stories/{story.pk}/opinions").json()["results"]
    } == {str(kept.pk): "DELETED", str(other.pk): "PUBLISHED"}
    assert reader.get(f"/api/opinions/{other.pk}").json()["represents_count"] == 0
    assert not Representation.objects.exists()
    assert not Position.objects.filter(user=owner).exists()
    assert not PositionEvent.objects.filter(pk__in=owned_event_ids).exists()
    for report in (
        ContentReport.objects.get(opinion=kept),
        ContentReport.objects.get(reply=own_reply),
    ):
        assert (report.state, report.resolution, report.body_snapshot) == (
            "RESOLVED",
            "CONTENT_DELETED",
            "",
        )
    filed = ContentReport.objects.get(opinion=other)
    assert filed.reporter_id is None and filed.state == "OPEN"
    account_audit.refresh_from_db()
    assert account_audit.actor_id is None and account_audit.actor_label == owner.username
    assert not ModerationAction.objects.filter(action="RESET_DISPLAY_NAME", actor=operator).exists()


def test_discussion_erasure_requires_the_callers_transaction():
    with pytest.raises(RuntimeError, match="caller-owned transaction"):
        erase_discussion_participation(None)


def test_publish_waiting_for_account_erasure_cannot_add_content(make_story):
    story, _ = make_story(303)
    owner, _ = make_client("erase-race")
    pid = Queue()

    def publish_after_authentication():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            with pytest.raises(ParticipationError, match="forbidden"):
                publish_opinion(
                    author_id=owner.pk,
                    story_id=story.pk,
                    client_request_id=uuid4(),
                    value="SUPPORT",
                    body="Do not preserve.",
                )

    with ThreadPoolExecutor(max_workers=1) as executor:
        with transaction.atomic():
            delete_account(owner)
            job = executor.submit(publish_after_authentication)
            child_pid = pid.get(timeout=5)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                owner_pid = cursor.fetchone()[0]
                deadline = monotonic() + 5
                while True:
                    cursor.execute("SELECT pg_blocking_pids(%s)", [child_pid])
                    if owner_pid in cursor.fetchone()[0]:
                        break
                    assert not job.done() and monotonic() < deadline
                    sleep(0.01)
        job.result(timeout=5)
    assert not Opinion.objects.filter(story=story).exists()
    assert not Position.objects.filter(story=story).exists()
