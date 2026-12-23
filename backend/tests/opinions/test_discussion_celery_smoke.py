"""Opt-in real-broker discussion refresh check (#94).

Three paraphrases published through the API dispatch their own refreshes after
commit; a separately running worker embeds, groups and persists them. Run it
like the News smoke check (`tests/news/test_news_celery_smoke.py` and the
worker infrastructure section of backend/README.md); excluded from default
`pytest` runs. The worker uses the offline deterministic provider.
"""

import time

import pytest

from opinions.models import DiscussionState, OpinionPerspective, Perspective

from .test_discussion_refresh import BRIDGE
from .test_participation_api import make_client, publish

TIMEOUT_SECONDS = 30


@pytest.mark.celery_smoke
@pytest.mark.django_db(transaction=True)
def test_three_published_paraphrases_become_one_perspective(make_story, settings):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    settings.OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS = 1
    story, _ = make_story(981)
    published = set()
    for number, body in enumerate(BRIDGE[:3]):
        _, client = make_client(f"smoke-{number}")
        response = publish(client, story, body=body)
        assert response.status_code == 201
        published.add(int(response.json()["id"]))

    # The last publish's own refresh sees all three, whatever the earlier ones did.
    deadline = time.monotonic() + TIMEOUT_SECONDS
    members = set()
    while time.monotonic() < deadline and members != published:
        time.sleep(0.2)
        members = set(
            OpinionPerspective.objects.filter(
                generation__story=story, generation__is_current=True
            ).values_list("opinion_id", flat=True)
        )
    assert members == published, "the worker did not build the Perspective in time"
    perspective = Perspective.objects.get(generation__story=story, generation__is_current=True)
    assert (perspective.position, perspective.member_count) == ("SUPPORT", 3)
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "CURRENT"
