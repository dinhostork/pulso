"""ADR-0007 invariants of the live Pulse (#87), driven through the Phase 4 write services."""

from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model

from opinions.application.moderation import remove_content, restore_content
from opinions.application.participation import delete_opinion, edit_opinion, publish_opinion
from opinions.application.pulse import pulse_for_viewer
from opinions.application.replies import create_reply
from opinions.application.representation import represent

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def discussion(make_story):
    story, _ = make_story(120)
    users = [
        get_user_model().objects.create_user(username=f"invariant-{n}", display_name=f"Reader {n}")
        for n in range(12)
    ]
    values = ["SUPPORT"] * 5 + ["OPPOSE"] * 4 + ["PARTIAL"] * 2 + ["UNDECIDED"]
    opinions = [
        publish_opinion(
            author_id=user.pk,
            story_id=story.pk,
            client_request_id=uuid4(),
            value=value,
            body=f"Reason {index}",
        )[0]
        for index, (user, value) in enumerate(zip(users, values, strict=True))
    ]
    operator = get_user_model().objects.create_user(username="invariant-operator", is_staff=True)
    return story, users, opinions, operator


def counts(story, viewer):
    body = pulse_for_viewer(story_id=story.pk, viewer_id=viewer.pk)
    return body["participant_count"], [entry["count"] for entry in body["distribution"]]


def test_published_opinions_are_counted(discussion):
    story, users, _, _ = discussion
    assert counts(story, users[0]) == (12, [5, 4, 2, 1])


def test_moderation_removal_suspends_and_restore_counts_again(discussion):
    story, users, opinions, operator = discussion

    remove_content(kind="opinion", target_id=opinions[0].pk, reason="spam", actor=operator)
    assert counts(story, users[1]) == (11, [4, 4, 2, 1])
    assert pulse_for_viewer(story_id=story.pk, viewer_id=users[0].pk)["viewer"] == {
        "position": "SUPPORT",
        "perspective_id": None,
    }

    restore_content(kind="opinion", target_id=opinions[0].pk, reason="appeal", actor=operator)
    assert counts(story, users[1]) == (12, [5, 4, 2, 1])


def test_deleting_an_opinion_withdraws_its_position(discussion):
    story, users, opinions, _ = discussion

    delete_opinion(opinion_id=opinions[5].pk, author_id=users[5].pk)

    assert counts(story, users[0]) == (11, [5, 3, 2, 1])
    assert pulse_for_viewer(story_id=story.pk, viewer_id=users[5].pk)["viewer"] == {
        "position": None,
        "perspective_id": None,
    }


def test_changing_position_moves_exactly_one_unit(discussion):
    story, users, opinions, _ = discussion

    edit_opinion(
        opinion_id=opinions[0].pk,
        author_id=users[0].pk,
        value="OPPOSE",
        body="Reason 0",
        expected_revision=1,
    )

    assert counts(story, users[1]) == (12, [4, 5, 2, 1])


def test_text_only_edits_replies_and_marks_change_nothing(discussion):
    story, users, opinions, _ = discussion
    before = pulse_for_viewer(story_id=story.pk, viewer_id=users[0].pk)

    edit_opinion(
        opinion_id=opinions[1].pk,
        author_id=users[1].pk,
        value="SUPPORT",
        body="A reworded reason",
        expected_revision=1,
    )
    create_reply(
        opinion_id=opinions[1].pk, author_id=users[6].pk, client_request_id=uuid4(), body="Agreed"
    )
    represent(opinion_id=opinions[1].pk, viewer_id=users[7].pk)

    assert pulse_for_viewer(story_id=story.pk, viewer_id=users[0].pk) == before
