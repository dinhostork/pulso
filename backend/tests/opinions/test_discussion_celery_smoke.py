"""Opt-in real-broker discussion refresh check (#94).

Three paraphrases published through the API dispatch their own refreshes after
commit; a separately running worker embeds, groups and persists them. Run it
like the News smoke check (`tests/news/test_news_celery_smoke.py` and the
worker infrastructure section of backend/README.md); excluded from default
`pytest` runs. The worker uses the offline deterministic provider.
"""

import pytest
from celery.exceptions import TimeoutError as CeleryTimeoutError

from opinions import tasks
from opinions.models import DiscussionState, OpinionPerspective, Perspective

from .test_discussion_refresh import BRIDGE
from .test_participation_api import make_client, publish

TIMEOUT_SECONDS = 30


@pytest.mark.celery_smoke
@pytest.mark.django_db(transaction=True)
def test_three_published_paraphrases_become_one_perspective(make_story, settings, monkeypatch):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    settings.OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS = 1
    dispatched = []
    send = tasks.refresh_discussion.apply_async

    def send_and_keep(**options):
        dispatched.append(send(**options))

    monkeypatch.setattr(tasks.refresh_discussion, "apply_async", send_and_keep)
    story, _ = make_story(981)
    published = set()
    for number, body in enumerate(BRIDGE[:3]):
        _, client = make_client(f"smoke-{number}")
        response = publish(client, story, body=body)
        assert response.status_code == 201
        published.add(int(response.json()["id"]))

    # Wait for every task, not only for the Perspective: one still running would
    # hold locks while the database is flushed after the test.
    assert len(dispatched) == 3
    try:
        outcomes = [result.get(timeout=TIMEOUT_SECONDS)["outcome"] for result in dispatched]
    except CeleryTimeoutError:
        pytest.fail(
            f"No worker consumed opinions.refresh_discussion within {TIMEOUT_SECONDS}s; "
            "start one with the command documented in backend/README.md "
            "(config.settings_smoke_worker)"
        )
    assert "current" in outcomes and set(outcomes) <= {"current", "noop", "superseded"}

    perspective = Perspective.objects.get(generation__story=story, generation__is_current=True)
    assert (perspective.position, perspective.member_count) == ("SUPPORT", 3)
    members = OpinionPerspective.objects.filter(perspective=perspective)
    assert set(members.values_list("opinion_id", flat=True)) == published
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "CURRENT"

    # What the worker stored is what an author reads (#100).
    perspectives = client.get(f"/api/stories/{story.pk}/pulse").json()["perspectives"]
    (item,) = perspectives["by_position"][0]["items"]
    assert (perspectives["state"], item["member_count"]) == ("CURRENT", 3)
    page = client.get(f"/api/perspectives/{item['id']}/opinions").json()
    assert {int(row["id"]) for row in page["results"]} == published
