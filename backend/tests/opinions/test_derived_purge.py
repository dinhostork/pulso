"""Erasure of derived data (#90, ADR-0016): no derived row outlives erased text."""

from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from accounts.application.deletion import delete_account
from opinions.application.erasure import erase_discussion_participation
from opinions.application.moderation import remove_content, restore_content
from opinions.application.participation import delete_opinion, edit_opinion, publish_opinion
from opinions.models import DiscussionState, OpinionEmbedding, OpinionPerspective

from .engine_rows import add_derived, derived_count
from .test_reports_api import staff

pytestmark = pytest.mark.django_db(transaction=True)


def _user(username):
    return get_user_model().objects.create_user(username=username, display_name="Ana Luz")


def _publish(user, story, value="SUPPORT"):
    opinion, _ = publish_opinion(
        author_id=user.pk,
        story_id=story.pk,
        client_request_id=uuid4(),
        value=value,
        body="A reason worth keeping.",
    )
    add_derived(opinion)
    return opinion


def test_author_delete_purges_in_the_same_transaction_and_keeps_others(make_story):
    story, _ = make_story(921)
    author, other = _user("purge-author"), _user("purge-other")
    erased, kept = _publish(author, story), _publish(other, story)
    with transaction.atomic():
        delete_opinion(opinion_id=erased.pk, author_id=author.pk)
        assert derived_count([erased.pk]) == 0
        assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "STALE"
    assert derived_count([erased.pk]) == 0
    assert derived_count([kept.pk]) == 2


def test_repeated_author_delete_is_a_no_op(make_story):
    story, _ = make_story(922)
    author = _user("purge-twice")
    opinion = _publish(author, story)
    assert delete_opinion(opinion_id=opinion.pk, author_id=author.pk)
    DiscussionState.objects.filter(story_id=story.pk).update(refresh_state="CURRENT")
    assert not delete_opinion(opinion_id=opinion.pk, author_id=author.pk)
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "CURRENT"


@pytest.mark.parametrize("entry", ["erase", "delete_account"])
def test_account_erasure_purges_every_story_and_removed_opinions(make_story, entry):
    first, _ = make_story(923)
    second, _ = make_story(924)
    third, _ = make_story(925)
    author, other = _user("erase-author"), _user("erase-other")
    published = _publish(author, second)
    removed = _publish(author, first, value="OPPOSE")
    remove_content(kind="opinion", target_id=removed.pk, reason="SPAM", actor=staff())
    kept = [_publish(other, story) for story in (first, second, third)]
    DiscussionState.objects.update(refresh_state="CURRENT")
    erased = [published.pk, removed.pk]

    with transaction.atomic():
        if entry == "erase":
            erase_discussion_participation(author)
        else:
            delete_account(author)
        assert derived_count(erased) == 0
    assert derived_count(erased) == 0
    assert all(derived_count([opinion.pk]) == 2 for opinion in kept)
    states = dict(DiscussionState.objects.values_list("story_id", "refresh_state"))
    assert states == {first.pk: "STALE", second.pk: "STALE", third.pk: "CURRENT"}


def test_account_erasure_locks_discussion_states_in_ascending_story_order(make_story):
    stories = [make_story(number)[0] for number in (928, 926, 927)]
    author = _user("ordered-author")
    for story in reversed(stories):
        _publish(author, story)
    table = DiscussionState._meta.db_table
    with CaptureQueriesContext(connection) as measured, transaction.atomic():
        erase_discussion_participation(author)
    upserts = [q["sql"] for q in measured if q["sql"].startswith(f'INSERT INTO "{table}"')]
    assert len(upserts) == 3
    locked = [int(sql.split("VALUES (")[1].split(",")[0]) for sql in upserts]
    assert locked == sorted(story.pk for story in stories)
    first_leaf = next(
        i for i, q in enumerate(measured) if 'UPDATE "opinions_contentreport"' in q["sql"]
    )
    last_state = max(i for i, q in enumerate(measured) if q["sql"] in upserts)
    assert last_state < first_leaf


def test_moderation_removal_keeps_derived_rows_for_restore(make_story):
    story, _ = make_story(929)
    opinion = _publish(_user("removed-author"), story)
    operator = staff()
    remove_content(kind="opinion", target_id=opinion.pk, reason="SPAM", actor=operator)
    assert derived_count([opinion.pk]) == 2
    restore_content(kind="opinion", target_id=opinion.pk, reason="OTHER", actor=operator)
    assert derived_count([opinion.pk]) == 2


def test_edit_keeps_stale_revision_rows_for_read_time_eligibility(make_story):
    story, _ = make_story(930)
    author = _user("editing-author")
    opinion = _publish(author, story)
    edit_opinion(
        opinion_id=opinion.pk,
        author_id=author.pk,
        value="SUPPORT",
        body="A sharper reason.",
        expected_revision=1,
    )
    assert OpinionEmbedding.objects.get(opinion=opinion).opinion_revision == 1
    assert OpinionPerspective.objects.get(opinion=opinion).opinion_revision == 1
