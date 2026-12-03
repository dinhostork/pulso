import pytest

from opinions.application.moderation import remove_content
from opinions.models import ModerationAction, Opinion, Position

from .test_participation_api import edit, make_client, publish
from .test_replies_concurrency import race
from .test_reports_api import staff

pytestmark = pytest.mark.django_db(transaction=True)


def test_edit_racing_removal_cannot_publish_after_moderation(make_story):
    story, _ = make_story(110)
    owner, client = make_client("writer")
    actor = staff()
    opinion = Opinion.objects.get(pk=publish(client, story, body="First wording.").json()["id"])
    response, _ = race(
        lambda: edit(client, f"/api/opinions/{opinion.pk}", body="Edited wording."),
        lambda: remove_content(kind="opinion", target_id=opinion.pk, reason="SPAM", actor=actor),
    )
    opinion.refresh_from_db()
    assert opinion.state == "REMOVED"
    assert Position.objects.get(user=owner, story=story).state == "SUSPENDED"
    if response.status_code == 200:
        assert (opinion.body, opinion.revision) == ("Edited wording.", 2)
    else:
        assert response.status_code == 409 and response.json()["code"] == "opinion_not_open"
        assert (opinion.body, opinion.revision) == ("First wording.", 1)
    assert ModerationAction.objects.filter(action="REMOVE", opinion=opinion).count() == 1
