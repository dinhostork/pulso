from uuid import uuid4

import pytest

from news.models import Story
from opinions.application.participation import ParticipationError
from opinions.application.replies import create_reply, delete_reply, edit_reply
from opinions.models import ContentReport, Opinion, Reply

from .test_discussion_read import create_opinion
from .test_participation_api import make_client

pytestmark = pytest.mark.django_db


def test_retry_scope_and_current_authoritative_reply(make_story):
    story, _ = make_story(80)
    reader, _ = make_client("reply-reader")
    owner, _ = make_client("reply-owner")
    other, _ = make_client("reply-other-owner")
    target = create_opinion(story, owner)
    other_target = create_opinion(story, other)
    attrs = {"opinion_id": target.pk, "author_id": reader.pk, "client_request_id": uuid4()}
    reply, created = create_reply(**attrs, body="Initial reply.")
    assert created
    repeated, created = create_reply(**attrs, body="Initial reply.")
    assert not created and repeated.pk == reply.pk
    with pytest.raises(ParticipationError, match="idempotency_conflict"):
        create_reply(**attrs, body="Different first revision.")
    with pytest.raises(ParticipationError, match="idempotency_conflict"):
        create_reply(**(attrs | {"opinion_id": other_target.pk}), body="Initial reply.")
    edited, updated = edit_reply(
        reply_id=reply.pk, author_id=reader.pk, body="Changed.", expected_revision=1
    )
    assert updated and edited.revision == 2
    replay, created = create_reply(**attrs, body="Initial reply.")
    assert not created and (replay.body, replay.revision) == ("Changed.", 2)


def test_edit_tombstoned_parent_and_purge_archived_reply_reports(make_story):
    story, _ = make_story(81)
    author, _ = make_client("owner")
    reply_author, _ = make_client("reply-author")
    reporter, _ = make_client("reply-reporter")
    second_reporter, _ = make_client("other-reporter")
    parent = create_opinion(story, author)
    reply, _ = create_reply(
        opinion_id=parent.pk, author_id=reply_author.pk, body="My reply.", client_request_id=uuid4()
    )
    Opinion.objects.filter(pk=parent.pk).update(state="DELETED", body="", position=None)
    edited, changed = edit_reply(
        reply_id=reply.pk,
        author_id=reply_author.pk,
        body="Edited beneath tombstone.",
        expected_revision=1,
    )
    assert changed and edited.revision == 2
    report = ContentReport.objects.create(
        reply=reply,
        reporter=reporter,
        reason="OTHER",
        target_revision=2,
        state="OPEN",
        body_snapshot=edited.body,
    )
    resolved = ContentReport.objects.create(
        reply=reply,
        reporter=second_reporter,
        reason="OTHER",
        target_revision=1,
        state="RESOLVED",
        resolution="DISMISSED",
        body_snapshot="",
    )
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    assert delete_reply(reply_id=reply.pk, author_id=reply_author.pk)
    assert not delete_reply(reply_id=reply.pk, author_id=reply_author.pk)
    reply.refresh_from_db()
    report.refresh_from_db()
    resolved.refresh_from_db()
    assert (reply.state, reply.body) == ("DELETED", "")
    assert report.state == "RESOLVED" and report.resolution == "CONTENT_DELETED"
    assert report.body_snapshot == "" and report.resolved_at is not None
    assert resolved.resolution == "DISMISSED"
    assert Reply.objects.filter(pk=reply.pk).count() == 1
