from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from news.models import Story
from opinions.models import Position

from .test_participation_api import make_client, publish


@pytest.mark.django_db
def test_integrity_command_handles_clean_and_inconsistent_states(make_story):
    story, _ = make_story(61)
    _, client = make_client("writer")
    assert publish(client, story).status_code == 201
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    out = StringIO()
    call_command("opinion_integrity", stdout=out)
    assert out.getvalue().splitlines() == [
        "active_without_published=0",
        "published_without_matching_active=0",
        "suspended_without_removed=0",
        "removed_without_matching_suspended=0",
        "open_report_empty_snapshot=0",
        "resolved_report_with_snapshot=0",
        "archived_with_participation=1",
    ]
    Position.objects.update(value="OPPOSE")
    out = StringIO()
    with pytest.raises(CommandError):
        call_command("opinion_integrity", stdout=out)
    assert "published_without_matching_active=1" in out.getvalue()
