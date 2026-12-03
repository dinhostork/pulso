"""Phase 4 HTTP and service acceptance over a Story built by the real pipeline."""

import json
import os
from io import StringIO
from pathlib import Path
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.management import call_command

from opinions.models import ContentReport, ModerationAction, Opinion, Position, PositionEvent, Reply
from tests.reading import test_reading_loop
from tests.reading.test_reading_loop import HARBOR, bearer, ok, story_of

recorded = test_reading_loop.recorded

FIXTURE = Path(__file__).resolve().parents[3] / "docs/contracts/opinion-core/discussion-loop.json"
TIME = "2026-09-25T12:30:00Z"
AUTHOR_REQUEST = UUID("11111111-1111-4111-8111-111111111111")
REPLY_REQUEST = UUID("22222222-2222-4222-8222-222222222222")


def stable(doc):
    """Normalize incidental IDs and timestamps only, never the observed state."""
    if isinstance(doc, list):
        return [stable(row) for row in doc]
    if not isinstance(doc, dict):
        return doc
    result = {}
    for key, value in doc.items():
        if key == "story_id":
            result[key] = "45"
        elif key == "opinion_id":
            result[key] = "29"
        elif key == "id":
            result[key] = "37" if "opinion_id" in doc else "29"
        elif key.endswith("_at") and value is not None:
            result[key] = TIME
        else:
            result[key] = stable(value)
    return result


def state(user, story, value, expected_state, events):
    row = Position.objects.get(user=user, story=story)
    assert (row.value, row.state) == (value, expected_state)
    assert (
        list(
            PositionEvent.objects.filter(position=row).order_by("pk").values_list("kind", flat=True)
        )
        == events
    )


def tombstone(row, mode):
    assert row["state"] == mode and row["reply_count"] == 1
    assert all(
        row[key] is None for key in ("author", "body", "position", "revision", "represents_count")
    )


def test_complete_discussion_loop(recorded):
    loaded, _ = recorded
    story = story_of(loaded, HARBOR)
    users = get_user_model()
    a = users.objects.create_user(username="acceptance-a", display_name="Fictional Lantern")
    b = users.objects.create_user(username="acceptance-b", display_name="Fictional Kestrel")
    operator = users.objects.create_user(username="acceptance-operator", is_staff=True)
    ha, hb = bearer(a), bearer(b)
    base = f"/api/stories/{story.pk}"
    assert ok(ha.get(base))["content_state"] == "CURRENT"
    assert ok(ha.get(base + "/participation"))["opinion"] is None

    payload = {
        "client_request_id": str(AUTHOR_REQUEST),
        "position": "SUPPORT",
        "body": "Strengthen the harbor shelter.",
    }
    initial = ok(ha.post(base + "/opinions", payload, format="json"), 201)
    assert ok(ha.post(base + "/opinions", payload, format="json")) == initial
    opinion_id = initial["id"]
    opinion = f"/api/opinions/{opinion_id}"
    reply = ok(
        hb.post(
            opinion + "/replies",
            {"client_request_id": str(REPLY_REQUEST), "body": "Start with the eastern pier."},
            format="json",
        ),
        201,
    )
    state(a, story, "SUPPORT", "ACTIVE", ["DECLARED"])
    assert not Position.objects.filter(user=b).exists()
    assert ok(hb.get(opinion))["reply_count"] == 1
    assert ok(hb.put(opinion + "/represents-me", {}, format="json"))["represents_count"] == 1
    assert ok(ha.get(opinion))["viewer"]["represents_me"] is False
    edited = ok(
        ha.patch(
            opinion,
            {
                "expected_revision": initial["revision"],
                "position": "PARTIAL",
                "body": "Strengthen the shelter after a public review.",
            },
            format="json",
        )
    )
    assert edited["revision"] == 2
    state(a, story, "PARTIAL", "ACTIVE", ["DECLARED", "CHANGED"])
    outdated = ok(hb.get(opinion))
    assert outdated["viewer"]["represents_me_outdated"] is True
    assert outdated["represents_count"] == 1 and outdated["reply_count"] == 1
    assert ok(hb.put(opinion + "/report", {"reason": "OTHER"}, format="json"))["reported"]
    report = ContentReport.objects.get(opinion_id=opinion_id)
    assert (report.state, report.body_snapshot) == ("OPEN", edited["body"])
    assert ok(ha.get(opinion))["viewer"]["reported"] is False

    args = ["--opinion", opinion_id, "--reason", "OTHER", "--actor", operator.username, "--apply"]
    call_command("opinion_moderate", "remove", *args, stdout=StringIO())
    removed = ok(hb.get(opinion))
    tombstone(removed, "REMOVED")
    owner_view = ok(ha.get(base + "/participation"))
    assert owner_view["opinion"]["body"] == edited["body"]
    assert owner_view["opinion"]["moderation"]["reason"] == "OTHER"
    state(a, story, "PARTIAL", "SUSPENDED", ["DECLARED", "CHANGED", "SUSPENDED"])
    report.refresh_from_db()
    assert (report.state, report.resolution, report.body_snapshot) == ("RESOLVED", "ACTIONED", "")
    assert ok(hb.get(opinion + "/replies"))["results"] == [reply]

    call_command("opinion_moderate", "restore", *args, stdout=StringIO())
    restored = ok(hb.get(opinion))
    assert restored["represents_count"] == restored["reply_count"] == 1
    assert restored["viewer"]["represents_me_outdated"] is True
    state(a, story, "PARTIAL", "ACTIVE", ["DECLARED", "CHANGED", "SUSPENDED", "REINSTATED"])
    ok(ha.delete(opinion), 204)
    deleted = ok(hb.get(opinion))
    tombstone(deleted, "DELETED")
    state(
        a,
        story,
        "PARTIAL",
        "WITHDRAWN",
        ["DECLARED", "CHANGED", "SUSPENDED", "REINSTATED", "WITHDRAWN"],
    )
    assert not Position.objects.filter(user=b).exists()
    call_command("account_delete", "--user", a.username, "--apply", stdout=StringIO())
    assert not users.objects.filter(pk=a.pk).exists()
    assert not Position.objects.exists() and not PositionEvent.objects.exists()
    erased = Opinion.objects.get(pk=opinion_id)
    assert (erased.author_id, erased.position, erased.body) == (None, None, "")
    assert Reply.objects.get(pk=reply["id"]).author_id == b.pk
    surviving = ok(hb.get(opinion + "/replies"))
    assert surviving["results"] == [reply]
    assert list(ModerationAction.objects.order_by("pk").values_list("action", flat=True)) == [
        "REMOVE",
        "RESTORE",
    ]
    call_command("opinion_integrity", stdout=StringIO())

    produced = stable(
        {
            "outdated": outdated,
            "removed": removed,
            "owner_removed": owner_view,
            "deleted": ok(hb.get(opinion)),
            "replies": surviving,
        }
    )
    if os.environ.get("PULSO_WRITE_DISCUSSION_LOOP_FIXTURE") == "1":
        FIXTURE.write_text(json.dumps(produced, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(FIXTURE.read_text()) == produced


def test_demo_is_opt_in_repeatable_and_refuses_nonfictional_stories(recorded):
    from django.core.management.base import CommandError
    from pytest import raises

    loaded, _ = recorded
    story = story_of(loaded, HARBOR)
    with raises(CommandError, match="only fictional"):
        call_command("opinion_demo_discussion", "--story", str(story.pk), stdout=StringIO())
    for article in story.story_articles.filter(is_primary=True).select_related("article__source"):
        source = article.article.source
        if not source.slug.startswith("fictional-"):
            source.slug = f"fictional-{source.slug}"
            source.save(update_fields=["slug"])
    args = ["--story", str(story.pk)]
    call_command("opinion_demo_discussion", *args, stdout=StringIO())
    assert not get_user_model().objects.exists()
    assert not Opinion.objects.exists()
    for _ in range(2):
        call_command("opinion_demo_discussion", *args, "--apply", stdout=StringIO())
    assert Opinion.objects.count() == Reply.objects.count() == 1
    accounts = get_user_model().objects.all()
    assert accounts.count() == 2 and not any(a.has_usable_password() for a in accounts)
    call_command("opinion_integrity", stdout=StringIO())
