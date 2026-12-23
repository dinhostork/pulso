"""Write-path hooks (#90): which Phase 4 writes mark the discussion STALE and dispatch."""

import logging
from dataclasses import dataclass
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, transaction

from accounts.application import set_display_name
from opinions import tasks
from opinions.application.discussion_state import mark_discussion_stale, purge_derived
from opinions.application.erasure import erase_discussion_participation
from opinions.application.moderation import (
    dismiss_reports,
    remove_content,
    report_content,
    reset_author_display_name,
    restore_content,
)
from opinions.application.participation import delete_opinion, edit_opinion, publish_opinion
from opinions.application.replies import create_reply, delete_reply, edit_reply
from opinions.application.representation import represent, unrepresent
from opinions.models import DiscussionState, Opinion, Reply

from .engine_rows import add_derived, derived_count
from .test_reports_api import staff

pytestmark = pytest.mark.django_db(transaction=True)
BODY = "Good proposal."


@pytest.fixture
def dispatched(monkeypatch, settings):
    """Record broker dispatches of the refresh task instead of sending them."""
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    calls = []
    monkeypatch.setattr(
        tasks.refresh_discussion,
        "apply_async",
        lambda args, countdown: calls.append((args, countdown)),
    )
    return calls


@dataclass
class World:
    story_id: int
    author: object
    reader: object
    operator: object
    opinion: Opinion
    reply: Reply


def _user(username):
    return get_user_model().objects.create_user(username=username, display_name="Ana Luz")


def _publish(user, story_id, *, request_id=None, value="SUPPORT", body=BODY):
    opinion, _ = publish_opinion(
        author_id=user.pk,
        story_id=story_id,
        client_request_id=request_id or uuid4(),
        value=value,
        body=body,
    )
    return opinion


@pytest.fixture
def world(make_story, dispatched):
    story, _ = make_story(901)
    author, reader = _user("hook-author"), _user("hook-reader")
    opinion = _publish(author, story.pk)
    reply, _ = create_reply(
        opinion_id=opinion.pk, author_id=reader.pk, client_request_id=uuid4(), body="A reply."
    )
    DiscussionState.objects.filter(story_id=story.pk).update(
        refresh_state="CURRENT", refresh_error="provider_failed"
    )
    dispatched.clear()
    return World(story.pk, author, reader, staff(), opinion, reply)


def _state(world):
    return DiscussionState.objects.values_list("refresh_state", "refresh_error", "updated_at").get(
        story_id=world.story_id
    )


def _delete_then_republish(w):
    delete_opinion(opinion_id=w.opinion.pk, author_id=w.author.pk)
    DiscussionState.objects.filter(story_id=w.story_id).update(refresh_state="CURRENT")
    return lambda: _publish(w.author, w.story_id)


def _remove_then_restore(w):
    remove_content(kind="opinion", target_id=w.opinion.pk, reason="SPAM", actor=w.operator)
    DiscussionState.objects.filter(story_id=w.story_id).update(refresh_state="CURRENT")
    return lambda: restore_content(
        kind="opinion", target_id=w.opinion.pk, reason="OTHER", actor=w.operator
    )


def _erase(w):
    with transaction.atomic():
        erase_discussion_participation(w.author)


def _edit(w, **change):
    fields = {"value": "SUPPORT", "body": BODY} | change
    return edit_opinion(
        opinion_id=w.opinion.pk, author_id=w.author.pk, expected_revision=1, **fields
    )


def _report_then_dismiss(w):
    report_content(kind="opinion", target_id=w.opinion.pk, reporter_id=w.reader.pk, reason="SPAM")
    return lambda: dismiss_reports(
        kind="opinion", target_id=w.opinion.pk, reason="OTHER", actor=w.operator
    )


def _reply_remove_then_restore(w):
    remove_content(kind="reply", target_id=w.reply.pk, reason="SPAM", actor=w.operator)
    return lambda: restore_content(
        kind="reply", target_id=w.reply.pk, reason="OTHER", actor=w.operator
    )


def _no_setup(operation):
    return lambda w: lambda: operation(w)


HOOKED = {
    "publish": lambda w: lambda: _publish(_user("hook-new"), w.story_id),
    "republish": _delete_then_republish,
    "edit_body": _no_setup(lambda w: _edit(w, body="A different reason.")),
    "edit_position": _no_setup(lambda w: _edit(w, value="OPPOSE")),
    "author_delete": _no_setup(
        lambda w: delete_opinion(opinion_id=w.opinion.pk, author_id=w.author.pk)
    ),
    "moderation_remove": _no_setup(
        lambda w: remove_content(
            kind="opinion", target_id=w.opinion.pk, reason="SPAM", actor=w.operator
        )
    ),
    "moderation_restore": _remove_then_restore,
    "account_erasure": _no_setup(_erase),
}

UNHOOKED = {
    "publish_replay": lambda w: (
        lambda: _publish(w.author, w.story_id, request_id=w.opinion.client_request_id)
    ),
    "no_op_edit": _no_setup(_edit),
    "reply_create": _no_setup(
        lambda w: create_reply(
            opinion_id=w.opinion.pk, author_id=w.author.pk, client_request_id=uuid4(), body="Hi."
        )
    ),
    "reply_edit": _no_setup(
        lambda w: edit_reply(
            reply_id=w.reply.pk, author_id=w.reader.pk, body="Edited.", expected_revision=1
        )
    ),
    "reply_delete": _no_setup(lambda w: delete_reply(reply_id=w.reply.pk, author_id=w.reader.pk)),
    "reply_moderation": _reply_remove_then_restore,
    "represent": _no_setup(lambda w: represent(opinion_id=w.opinion.pk, viewer_id=w.reader.pk)),
    "unrepresent": lambda w: (
        represent(opinion_id=w.opinion.pk, viewer_id=w.reader.pk),
        lambda: unrepresent(opinion_id=w.opinion.pk, viewer_id=w.reader.pk),
    )[1],
    "report": _no_setup(
        lambda w: report_content(
            kind="opinion", target_id=w.opinion.pk, reporter_id=w.reader.pk, reason="SPAM"
        )
    ),
    "report_dismissal": _report_then_dismiss,
    "display_name_change": _no_setup(lambda w: set_display_name(w.author, "Bea Sol")),
    "display_name_reset": _no_setup(
        lambda w: reset_author_display_name(user=w.author, actor=w.operator)
    ),
}


@pytest.mark.parametrize("name", HOOKED)
def test_hooked_write_marks_stale_and_dispatches_once_after_commit(name, world, dispatched):
    operation = HOOKED[name](world)
    dispatched.clear()
    before = _state(world)
    with transaction.atomic():
        operation()
        assert dispatched == [], "dispatch must wait for the commit"
    state, error, updated_at = _state(world)
    assert (state, error) == ("STALE", "") and updated_at > before[2]
    assert dispatched == [((world.story_id,), 20)]


@pytest.mark.parametrize("name", HOOKED)
def test_rolled_back_hooked_write_changes_and_dispatches_nothing(name, world, dispatched):
    operation = HOOKED[name](world)
    dispatched.clear()
    before = _state(world)
    with pytest.raises(RuntimeError, match="rollback"), transaction.atomic():
        operation()
        raise RuntimeError("rollback")
    assert _state(world) == before and dispatched == []


@pytest.mark.parametrize("name", UNHOOKED)
def test_unhooked_write_leaves_state_and_dispatch_untouched(name, world, dispatched):
    operation = UNHOOKED[name](world)
    dispatched.clear()
    before = _state(world)
    operation()
    assert _state(world) == before and dispatched == []


def test_first_hooked_write_creates_the_state_row(make_story, dispatched):
    story, _ = make_story(902)
    assert not DiscussionState.objects.filter(story_id=story.pk).exists()
    _publish(_user("first-writer"), story.pk)
    row = DiscussionState.objects.get(story_id=story.pk)
    assert (row.refresh_state, row.refresh_error, row.attempts) == ("STALE", "", 0)
    assert dispatched == [((story.pk,), 20)]


def test_several_marks_in_one_transaction_dispatch_once_per_story(make_story, dispatched):
    first, _ = make_story(903)
    second, _ = make_story(904)
    with transaction.atomic():
        for story in (first, second, first, second, first):
            mark_discussion_stale(story.pk)
    assert sorted(dispatched) == [((first.pk,), 20), ((second.pk,), 20)]


def test_rolled_back_savepoint_does_not_suppress_a_later_dispatch(make_story, dispatched):
    story, _ = make_story(905)
    with transaction.atomic():
        with pytest.raises(RuntimeError), transaction.atomic():
            mark_discussion_stale(story.pk)
            raise RuntimeError("undo the savepoint")
        assert not DiscussionState.objects.filter(story_id=story.pk).exists()
        mark_discussion_stale(story.pk)
    assert dispatched == [((story.pk,), 20)]


def test_hooks_capture_on_commit_callbacks(
    make_story, dispatched, django_capture_on_commit_callbacks
):
    story, _ = make_story(906)
    with transaction.atomic():
        with django_capture_on_commit_callbacks() as callbacks:
            mark_discussion_stale(story.pk)
            mark_discussion_stale(story.pk)
        assert len([c for c in callbacks if type(c).__name__ == "_RefreshDispatch"]) == 1
    assert dispatched == [((story.pk,), 20)]


def test_disabled_dispatch_still_marks_stale(make_story, dispatched, settings):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = False
    story, _ = make_story(907)
    _publish(_user("quiet-writer"), story.pk)
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "STALE"
    assert dispatched == []


def test_mark_requires_a_caller_transaction(make_story):
    story, _ = make_story(908)
    assert not connection.in_atomic_block
    with pytest.raises(RuntimeError, match="caller-owned transaction"):
        mark_discussion_stale(story.pk)
    with pytest.raises(RuntimeError, match="caller-owned transaction"):
        purge_derived([], story.pk)


def test_broker_failure_after_commit_is_logged_and_the_write_stands(
    make_story, monkeypatch, settings, caplog
):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True

    def broken(args, countdown):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.refresh_discussion, "apply_async", broken)
    story, _ = make_story(909)
    with caplog.at_level(logging.WARNING, logger="pulso.opinions.engine"):
        opinion = _publish(_user("unlucky-writer"), story.pk)
    assert Opinion.objects.filter(pk=opinion.pk, state="PUBLISHED").exists()
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "STALE"
    failure = next(r for r in caplog.records if r.getMessage() == "discussion_dispatch")
    assert (failure.outcome, failure.exception_class) == ("dispatch_failed", "ConnectionError")


def test_mark_and_purge_log_bounded_metadata_without_ids(world, caplog):
    add_derived(world.opinion)
    caplog.set_level("INFO", logger="pulso.opinions.engine")
    delete_opinion(opinion_id=world.opinion.pk, author_id=world.author.pk)
    _publish(_user("logged-writer"), world.story_id)
    marks = [r for r in caplog.records if r.getMessage() == "discussion_mark"]
    assert [(r.operation, r.outcome, r.count) for r in marks] == [
        ("discussion_mark", "purged", 2),
        ("discussion_mark", "marked", 1),
    ]
    for record in marks:
        assert not {"story_id", "opinion_id", "user_id", "opinion_ids"} & set(record.__dict__)
    assert derived_count([world.opinion.pk]) == 0


def test_refresh_stub_is_registered_and_logs_not_implemented(caplog):
    from config.celery import app

    assert "opinions.refresh_discussion" in app.tasks
    with caplog.at_level(logging.INFO, logger="pulso.opinions.engine"):
        tasks.refresh_discussion.run(1)
    record = next(r for r in caplog.records if r.getMessage() == "discussion_refresh")
    assert (record.operation, record.outcome) == ("discussion_refresh", "not_implemented")
