"""The reconciliation sweep (#94): which discussions it dispatches, and how many."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from news.models import Story
from opinions import tasks
from opinions.application.discussion_reconcile import reconciliation_candidates
from opinions.application.discussion_refresh import refresh_discussion
from opinions.application.participation import delete_opinion, publish_opinion
from opinions.models import DiscussionGeneration, DiscussionState

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("engine_integrity"),
]


@pytest.fixture
def discuss(make_story):
    """A Story with one published Opinion, whose state was last touched `idle` ago."""

    def factory(number, state="STALE", idle=timedelta(0)):
        story, _ = make_story(number)
        author = get_user_model().objects.create_user(
            username=f"sweep-{number}", display_name="Ana Luz"
        )
        publish_opinion(
            author_id=author.pk,
            story_id=story.pk,
            client_request_id=uuid4(),
            value="SUPPORT",
            body="A reason worth keeping.",
        )
        DiscussionState.objects.filter(story_id=story.pk).update(
            refresh_state=state, updated_at=timezone.now() - idle
        )
        return story

    return factory


@pytest.mark.parametrize(
    ("state", "idle", "selected"),
    [
        ("STALE", timedelta(minutes=1, seconds=50), False),
        ("STALE", timedelta(minutes=2, seconds=5), True),
        ("FAILED", timedelta(minutes=29), False),
        ("FAILED", timedelta(minutes=31), True),
    ],
)
def test_idle_states_are_selected_after_their_own_delay(discuss, state, idle, selected):
    story = discuss(961, state, idle)
    assert reconciliation_candidates() == ([story.pk] if selected else [])


def test_archived_stories_are_never_selected(discuss):
    idle = discuss(961, "STALE", timedelta(hours=1))
    unmarked, outdated = discuss(962), discuss(963, "CURRENT")
    DiscussionState.objects.filter(story_id=unmarked.pk).delete()
    assert set(reconciliation_candidates()) == {idle.pk, unmarked.pk, outdated.pk}
    Story.objects.update(status=Story.Status.ARCHIVED)
    assert reconciliation_candidates() == []


def test_a_discussion_older_than_the_write_hooks_is_selected_until_refreshed(discuss, make_story):
    story = discuss(961)
    make_story(962)  # A Story nobody discussed is not a candidate.
    DiscussionState.objects.all().delete()
    assert reconciliation_candidates() == [story.pk]
    assert refresh_discussion(story.pk).outcome == "current"
    assert reconciliation_candidates() == []


def test_a_story_with_only_deleted_opinions_and_no_state_is_not_selected(discuss):
    story = discuss(961)
    opinion = story.opinion_set.get()
    delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)
    DiscussionState.objects.all().delete()
    assert reconciliation_candidates() == []


@pytest.mark.parametrize("change", ["model", "clustering", "counterpoint", "labeler"])
def test_a_current_discussion_built_with_other_keys_is_selected_until_rebuilt(
    discuss, change, settings, monkeypatch
):
    story = discuss(961)
    refresh_discussion(story.pk)
    assert reconciliation_candidates() == []
    if change == "clustering":
        settings.OPINIONS_GROUPING_MAX_DISTANCE = 0.2
    elif change == "counterpoint":
        settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY = 0.9
    elif change == "labeler":
        monkeypatch.setattr("opinions.domain.labels.KeyTermLabeler.key", "other@1")
    else:
        DiscussionGeneration.objects.update(model_key="other:model@1")
    assert reconciliation_candidates() == [story.pk]
    if change != "model":
        assert refresh_discussion(story.pk).outcome == "current"
        assert reconciliation_candidates() == []


def test_the_batch_is_bounded_and_takes_the_longest_idle_first(discuss, settings):
    settings.OPINIONS_DISCUSSION_RECONCILE_BATCH = 3
    outdated = discuss(961, "CURRENT")
    unmarked = discuss(962)
    DiscussionState.objects.filter(story_id=unmarked.pk).delete()
    recent = discuss(963, "STALE", timedelta(minutes=5))
    oldest = discuss(964, "FAILED", timedelta(hours=2))
    assert reconciliation_candidates() == [oldest.pk, recent.pk, unmarked.pk]
    settings.OPINIONS_DISCUSSION_RECONCILE_BATCH = 4
    assert reconciliation_candidates() == [oldest.pk, recent.pk, unmarked.pk, outdated.pk]


def test_the_sweep_dispatches_tasks_that_expire_and_logs_counts_only(discuss, monkeypatch, caplog):
    story = discuss(961, "STALE", timedelta(minutes=5))
    before = DiscussionState.objects.get().updated_at
    calls = []
    monkeypatch.setattr(tasks.refresh_discussion, "apply_async", lambda **o: calls.append(o))
    with caplog.at_level("INFO", logger="pulso.opinions.engine"):
        assert tasks.reconcile_discussions.run() == {"dispatched": 1}
    assert calls == [{"args": (story.pk,), "kwargs": {"trigger": "sweep"}, "expires": 300}]
    assert DiscussionState.objects.get().updated_at == before
    record = next(r for r in caplog.records if r.getMessage() == "discussion_reconcile")
    assert (record.operation, record.outcome) == ("discussion_reconcile", "ok")
    assert (record.dispatched, record.limit) == (1, 200)
    assert not {"story_id", "story_ids"} & set(record.__dict__)
