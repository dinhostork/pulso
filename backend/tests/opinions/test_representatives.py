"""Representatives and labels as persisted by the refresh (#95)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from opinions.application.discussion_refresh import refresh_discussion
from opinions.application.participation import delete_opinion
from opinions.application.replies import create_reply
from opinions.application.representation import represent
from opinions.domain.representatives import representative_ranks
from opinions.models import (
    DiscussionState,
    Opinion,
    OpinionPerspective,
    Perspective,
    Representation,
)

from .test_discussion_refresh import OTHER, publish, user

MEMBERS = (
    "The new bridge will cut travel times for rural families.",
    "The new bridge will cut travel times for many rural families.",
    "The new bridge will really cut travel times for rural families.",
    "The new bridge will cut travel times for poor rural families, surely.",
    "The new bridge will cut long travel times for all rural families.",
)


def test_ranks_follow_similarity_then_opinion_id():
    assert representative_ranks({4: 0.8, 9: 0.9, 2: 0.8, 7: 0.8}) == {9: 1, 2: 2, 4: 3}
    assert representative_ranks({5: -0.1, 6: 0.0}) == {6: 1, 5: 2}
    assert representative_ranks({}) == {}


def stored(story):
    """The label, and the bodies of the representatives in rank order."""

    perspective = Perspective.objects.get(generation__story=story, generation__is_current=True)
    ranked = perspective.memberships.filter(representative_rank__isnull=False)
    rows = ranked.order_by("representative_rank").values_list(
        "representative_rank", "opinion__body"
    )
    assert [rank for rank, _ in rows] == [1, 2, 3]
    return tuple(perspective.label_terms), [body for _, body in rows]


def rebuild(story):
    DiscussionState.objects.filter(story=story).update(refresh_state="STALE")
    assert refresh_discussion(story.pk).outcome == "current"


@pytest.fixture
def bridge(make_story):
    story, _ = make_story(971)
    opinions = [publish(story, f"rep-{n}", body) for n, body in enumerate(MEMBERS)]
    publish(story, "rep-other", OTHER)
    assert refresh_discussion(story.pk).outcome == "current"
    return story, opinions


pytestmark = pytest.mark.django_db(transaction=True)


def test_the_three_most_similar_members_are_ranked(bridge):
    story, opinions = bridge
    members = OpinionPerspective.objects.filter(generation__story=story)
    assert members.count() == len(opinions)
    expected = members.order_by("-similarity", "opinion_id")[:3]
    ranked = members.filter(representative_rank__isnull=False).order_by("representative_rank")
    assert list(ranked) == list(expected)
    assert len(stored(story)[0]) >= 2


def test_marks_replies_and_recency_change_nothing(bridge):
    story, opinions = bridge
    before = stored(story)
    least = OpinionPerspective.objects.filter(generation__story=story).order_by("similarity")[0]
    for number in range(4):
        viewer = user(f"rep-fan-{number}")
        represent(opinion_id=least.opinion_id, viewer_id=viewer.pk)
        create_reply(
            opinion_id=least.opinion_id,
            author_id=viewer.pk,
            client_request_id=uuid4(),
            body="Trams would serve rural families better.",
        )
    assert Representation.objects.count() == 4
    rebuild(story)
    assert stored(story) == before
    for age, opinion in enumerate(opinions):
        Opinion.objects.filter(pk=opinion.pk).update(
            created_at=timezone.now() - timedelta(days=age)
        )
    rebuild(story)
    assert stored(story) == before


def test_creation_order_changes_nothing(bridge, make_story):
    story, _ = bridge
    reverse, _ = make_story(972)
    publish(reverse, "rev-other", OTHER)
    for number, body in enumerate(reversed(MEMBERS)):
        publish(reverse, f"rev-{number}", body)
    assert refresh_discussion(reverse.pk).outcome == "current"
    assert stored(reverse) == stored(story)


def test_another_story_never_changes_a_label(bridge, make_story):
    story, _ = bridge
    before = stored(story)
    other, _ = make_story(973)
    for number in range(6):
        publish(other, f"far-{number}", f"Bridge travel times matter to families, reason {number}.")
    refresh_discussion(other.pk)
    rebuild(story)
    assert stored(story) == before


def test_a_superseded_generation_keeps_no_label(bridge):
    """Erased words must not survive in the generations kept for the operator."""

    story, opinions = bridge
    delete_opinion(opinion_id=opinions[0].pk, author_id=opinions[0].author_id)
    assert refresh_discussion(story.pk).outcome == "current"
    perspectives = Perspective.objects.filter(generation__story=story)
    assert perspectives.count() == 2
    assert perspectives.get(generation__is_current=False).label_terms == []
    assert len(perspectives.get(generation__is_current=True).label_terms) >= 2


def test_perspectives_without_a_label_are_counted(make_story, monkeypatch):
    story, _ = make_story(974)
    for number, body in enumerate(MEMBERS[:3]):
        publish(story, f"none-{number}", body)
    monkeypatch.setattr("opinions.domain.labels.MIN_TERM_MEMBERS", 4)
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.group_count, result.unlabelled_count) == ("current", 1, 1)
    assert Perspective.objects.get().label_terms == []
