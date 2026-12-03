import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from news.models import Story
from opinions.models import ContentReport, ModerationAction, Opinion, Position

from .test_participation_api import make_client, publish
from .test_reports_api import send_report, staff

pytestmark = pytest.mark.django_db(transaction=True)


def test_dry_run_actor_validation_and_apply(make_story):
    story, _ = make_story(108)
    _, author = make_client("writer")
    _, reporter = make_client("reporter")
    staff()
    inactive = staff("inactive-staff")
    inactive.is_active = False
    inactive.save(update_fields=["is_active"])
    make_client("not-staff")
    opinion = Opinion.objects.get(pk=publish(author, story).json()["id"])
    send_report(reporter, "opinion", opinion)
    args = ["remove", "--opinion", str(opinion.pk), "--reason", "SPAM"]
    output = StringIO()
    for actor in ("missing", "inactive-staff", "not-staff"):
        with pytest.raises(CommandError, match="existing active staff"):
            call_command("opinion_moderate", *args, "--actor", actor, "--apply", stdout=output)
    with CaptureQueriesContext(connection) as measured:
        call_command("opinion_moderate", *args, "--actor", "operator", stdout=output)
    assert "Dry run" in output.getvalue()
    assert all(not x["sql"].lstrip().startswith(("INSERT", "UPDATE", "DELETE")) for x in measured)
    assert not ModerationAction.objects.exists()
    opinion.refresh_from_db()
    assert opinion.state == "PUBLISHED" and Position.objects.get().state == "ACTIVE"
    assert ContentReport.objects.get().state == "OPEN"
    call_command("opinion_moderate", *args, "--actor", "operator", "--apply", stdout=output)
    opinion.refresh_from_db()
    assert opinion.state == "REMOVED"
    assert "Applied" in output.getvalue() and ModerationAction.objects.count() == 1


def test_reports_are_grouped_and_content_is_opt_in_stdout_only(make_story, monkeypatch):
    story, _ = make_story(109)
    _, author = make_client("writer")
    _, first = make_client("hidden-reporter")
    _, second = make_client("second-hidden")
    staff()
    opinion = Opinion.objects.get(
        pk=publish(author, story, body="Original snapshot secret.").json()["id"]
    )
    assert send_report(first, "opinion", opinion, "SPAM").status_code == 200
    assert send_report(second, "opinion", opinion, "SPAM").status_code == 200
    Opinion.objects.filter(pk=opinion.pk).update(body="Current body secret.")
    recorded = []
    monkeypatch.setattr(
        "opinions.application.moderation.logger.info",
        lambda message, **fields: recorded.append((message, fields)),
    )
    output = StringIO()
    call_command("opinion_reports", stdout=output)
    line = output.getvalue()
    assert "secret" not in line and "hidden" not in line
    report = json.loads(line)
    assert report["reason_counts"] == {"SPAM": 2}
    assert report["story_id"] == story.pk and report["target_id"] == opinion.pk
    assert report["first_reported"] <= report["last_reported"]
    output = StringIO()
    call_command("opinion_reports", "--show-content", stdout=output)
    report = json.loads(output.getvalue())
    assert report["current_body"] == "Current body secret."
    assert report["snapshots"] == ["Original snapshot secret."] * 2
    assert recorded == []
    call_command(
        "opinion_moderate",
        "dismiss",
        "--opinion",
        str(opinion.pk),
        "--reason",
        "OTHER",
        "--note",
        "Private operator note",
        "--actor",
        "operator",
        "--apply",
        stdout=StringIO(),
    )
    assert recorded == [
        (
            "moderation",
            {"extra": {"operation": "reports_dismiss", "outcome": "dismissed", "count": 2}},
        )
    ]
    assert ContentReport.objects.filter(state="RESOLVED", body_snapshot="").count() == 2


def test_integrity_detects_removed_position_mismatch_and_missing_snapshot(make_story):
    story, _ = make_story(111, status=Story.Status.ACTIVE)
    _, author = make_client("writer")
    reporter, _ = make_client("reporter")
    opinion = Opinion.objects.get(pk=publish(author, story).json()["id"])
    Opinion.objects.filter(pk=opinion.pk).update(state="REMOVED")
    ContentReport.objects.create(
        reporter=reporter,
        opinion=opinion,
        reason="OTHER",
        state="OPEN",
        target_revision=1,
        body_snapshot="",
    )
    out = StringIO()
    with pytest.raises(CommandError):
        call_command("opinion_integrity", stdout=out)
    assert "removed_without_matching_suspended=1" in out.getvalue()
    assert "open_report_empty_snapshot=1" in out.getvalue()


def test_reset_display_name_command_requires_apply(make_story):
    story, _ = make_story(112)
    user, client = make_client("target")
    staff()
    args = ["reset-display-name", "--user", "target", "--actor", "operator"]
    call_command("opinion_moderate", *args, stdout=StringIO())
    user.refresh_from_db()
    assert user.display_name is not None
    assert not ModerationAction.objects.exists()
    call_command("opinion_moderate", *args, "--apply", stdout=StringIO())
    user.refresh_from_db()
    assert user.display_name is None
    assert publish(client, story).json()["code"] == "display_name_required"
