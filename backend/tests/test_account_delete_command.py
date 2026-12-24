import json
from io import StringIO
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.utils import timezone

from accounts.application.deletion import AccountDeletionRefused, delete_account
from accounts.models import User
from config.logging import JsonLinesFormatter
from opinions.models import Opinion, Position, PositionEvent
from reading.models import Bookmark, FeedImpression
from recommendation.models import InterestSelection
from tests.opinions import conftest as opinion_fixtures
from tests.opinions.test_participation_api import make_client, publish

pytestmark = pytest.mark.django_db(transaction=True)
make_story = opinion_fixtures.make_story
offline_dns = opinion_fixtures.offline_dns


def snapshot(*models):
    return [list(model.objects.order_by("pk").values()) for model in models]


def test_account_delete_preview_and_apply(make_story, caplog):
    story, _ = make_story(304)
    account, client = make_client("private-account")
    publish(client, story, body="Private account text.")
    Bookmark.objects.create(user=account, story=story)
    now = timezone.now()
    FeedImpression.objects.create(
        user=account,
        story=story,
        original_story_id=story.pk,
        event_id=uuid4(),
        feed_session_id=uuid4(),
        position=0,
        surface="HOME_FEED",
        policy_version=1,
        occurred_at=now,
        received_at=now,
    )
    InterestSelection.objects.create(user=account, area="HEALTH")
    models = (
        User,
        Opinion,
        Position,
        PositionEvent,
        Bookmark,
        FeedImpression,
        InterestSelection,
    )
    before = snapshot(*models)
    output = StringIO()

    call_command("account_delete", "--user", account.username, stdout=output)
    assert snapshot(*models) == before
    assert "Dry run:" in output.getvalue()
    assert "opinions=1" in output.getvalue() and "positions=1" in output.getvalue()
    assert "bookmarks=1" in output.getvalue() and "impressions=1" in output.getvalue()
    assert "interest_areas=1" in output.getvalue() and "HEALTH" not in output.getvalue()
    assert "Private account text." not in output.getvalue()
    call_command("account_delete", "--user", account.username, "--apply", stdout=output)
    assert "Applied:" in output.getvalue()
    assert not User.objects.filter(pk=account.pk).exists()
    assert not Bookmark.objects.exists() and not FeedImpression.objects.exists()
    assert not InterestSelection.objects.exists()
    assert Opinion.objects.get().body == ""
    call_command("opinion_integrity", stdout=StringIO())
    log = [
        record for record in caplog.records if getattr(record, "operation", "") == "account_delete"
    ]
    assert [record.outcome for record in log] == ["dry_run", "deleted"]
    payload = json.loads(JsonLinesFormatter().format(log[-1]))
    assert payload["operation"] == "account_delete"
    assert payload["opinions_count"] == payload["bookmarks_count"] == 1
    assert payload["interest_areas_count"] == 1
    assert "private-account" not in str(payload) and "Private account text." not in str(payload)


def test_superuser_requires_explicit_override():
    admin = User.objects.create_superuser(username="root-account", password="secret")
    with pytest.raises(CommandError, match="--allow-superuser"):
        call_command("account_delete", "--user", admin.username)
    with pytest.raises(CommandError, match="--allow-superuser"):
        call_command("account_delete", "--user", admin.username, "--apply")
    assert User.objects.filter(pk=admin.pk).exists()
    call_command(
        "account_delete",
        "--user",
        admin.username,
        "--apply",
        "--allow-superuser",
        stdout=StringIO(),
    )
    assert not User.objects.filter(pk=admin.pk).exists()


def test_missing_account_is_refused():
    with pytest.raises(CommandError, match="does not exist"):
        call_command("account_delete", "--user", "absent-account")


def test_failure_after_erasure_rolls_back_everything(make_story, monkeypatch, caplog):
    story, _ = make_story(305)
    account, client = make_client("half-erasure")
    publish(client, story, body="Do not erase on failure.")
    models = (User, Opinion, Position, PositionEvent)
    before = snapshot(*models)

    def fail_after_erasure(self):
        assert Opinion.objects.get().state == "DELETED"
        raise IntegrityError("sensitive database diagnostic")

    monkeypatch.setattr(User, "delete", fail_after_erasure)
    with pytest.raises(CommandError, match="no changes were committed") as caught:
        call_command("account_delete", "--user", account.username, "--apply")
    assert "sensitive database diagnostic" not in str(caught.value)
    outcomes = [
        record.outcome
        for record in caplog.records
        if getattr(record, "operation", "") == "account_delete"
    ]
    assert outcomes == ["failed"]
    assert "sensitive database diagnostic" not in caplog.text
    assert snapshot(*models) == before


def test_service_does_not_reuse_a_stale_account():
    account = User.objects.create(username="stale-account")
    delete_account(account)

    with pytest.raises(AccountDeletionRefused, match="does not exist"):
        delete_account(account)
