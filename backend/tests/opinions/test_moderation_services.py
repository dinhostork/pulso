import pytest

from opinions.application.moderation import (
    remove_content,
    reset_author_display_name,
    restore_content,
)
from opinions.application.participation import ParticipationError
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


def test_remove_restore_preserves_marks_and_audit_history(make_story):
    story, _ = make_story(104)
    owner, author = make_client("owner")
    reporter, client = make_client("reporter")
    operator = staff()
    opinion = Opinion.objects.get(
        pk=publish(author, story, body="Private after removal.").json()["id"]
    )
    create_reply(opinion, reporter)
    mark = Representation.objects.create(opinion=opinion, user=reporter, opinion_revision=1)
    assert send_report(client, "opinion", opinion).status_code == 200

    assert (
        remove_content(
            kind="opinion",
            target_id=opinion.pk,
            reason="SPAM",
            note="Review decision.",
            actor=operator,
        )
        == 1
    )
    position = Position.objects.get(user=owner, story=story)
    assert position.state == "SUSPENDED"
    report = ContentReport.objects.get()
    assert (report.state, report.resolution, report.body_snapshot) == ("RESOLVED", "ACTIONED", "")
    assert Representation.objects.get().pk == mark.pk
    tombstone = client.get(f"/api/stories/{story.pk}/opinions").json()["results"][0]
    assert (tombstone["state"], tombstone["body"], tombstone["represents_count"]) == (
        "REMOVED",
        None,
        None,
    )
    mine = author.get(f"/api/stories/{story.pk}/participation").json()["opinion"]
    assert mine["body"] == "Private after removal." and mine["moderation"]["reason"] == "SPAM"
    assert mine["moderation"]["removed_at"]
    assert client.get(f"/api/stories/{story.pk}/participation").json()["opinion"] is None
    before = list(ModerationAction.objects.values())
    assert len(before) == 1 and before[0]["actor_label"] == operator.username
    restore_content(kind="opinion", target_id=opinion.pk, reason="OTHER", actor=operator)
    position.refresh_from_db()
    assert position.state == "ACTIVE" and position.value == "SUPPORT"
    assert list(PositionEvent.objects.order_by("pk").values_list("kind", flat=True)) == [
        "DECLARED",
        "SUSPENDED",
        "REINSTATED",
    ]
    restored = client.get(f"/api/opinions/{opinion.pk}").json()
    assert restored["represents_count"] == 1 and restored["viewer"]["represents_me"]
    assert list(ModerationAction.objects.filter(pk=before[0]["id"]).values()) == before


def test_removed_opinion_without_replies_is_hidden_and_deleted_cannot_be_restored(make_story):
    story, _ = make_story(105)
    owner, client = make_client("owner")
    _, reader = make_client("reader")
    operator = staff()
    opinion = Opinion.objects.get(pk=publish(client, story).json()["id"])
    remove_content(kind="opinion", target_id=opinion.pk, reason="HARASSMENT", actor=operator)
    assert reader.get(f"/api/stories/{story.pk}/opinions").json()["results"] == []
    assert client.delete(f"/api/opinions/{opinion.pk}").status_code == 204
    assert Position.objects.get(user=owner).state == "WITHDRAWN"
    opinion.refresh_from_db()
    assert (opinion.state, opinion.position, opinion.body) == ("DELETED", None, "")
    before = list(ModerationAction.objects.values())
    with pytest.raises(ParticipationError, match="content_not_removed"):
        restore_content(kind="opinion", target_id=opinion.pk, reason="OTHER", actor=operator)
    assert list(ModerationAction.objects.values()) == before


def test_reply_removal_and_restore_do_not_change_position(make_story):
    story, _ = make_story(106)
    _, author = make_client("owner")
    responder, _ = make_client("responder")
    _, reader = make_client("reader")
    operator = staff()
    opinion = Opinion.objects.get(pk=publish(author, story).json()["id"])
    reply = create_reply(opinion, responder)
    assert send_report(reader, "reply", reply).status_code == 200
    positions = list(Position.objects.values())
    assert remove_content(kind="reply", target_id=reply.pk, reason="SPAM", actor=operator) == 1
    assert reader.get(f"/api/opinions/{opinion.pk}/replies").json()["results"] == []
    assert reader.get(f"/api/opinions/{opinion.pk}").json()["reply_count"] == 0
    restore_content(kind="reply", target_id=reply.pk, reason="OTHER", actor=operator)
    assert len(reader.get(f"/api/opinions/{opinion.pk}/replies").json()["results"]) == 1
    assert list(Position.objects.values()) == positions and PositionEvent.objects.count() == 1


def test_reset_name_uses_accounts_and_blocks_new_post(make_story):
    story, _ = make_story(107)
    owner, author = make_client("owner")
    operator = staff()
    reset_author_display_name(user=owner, actor=operator)
    owner.refresh_from_db()
    assert owner.display_name is None and owner.username == "owner"
    audit = ModerationAction.objects.get()
    assert (audit.target_user_id, audit.action, audit.actor_label) == (
        owner.pk,
        "RESET_DISPLAY_NAME",
        operator.username,
    )
    assert publish(author, story).json()["code"] == "display_name_required"
