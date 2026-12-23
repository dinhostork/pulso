"""DiscussionState as the derived-write mutex (#90): races between writes and a refresh.

The refresh is simulated as #94 specifies it: lock DiscussionState FOR UPDATE,
re-read each Opinion's state and revision (never locking it), and write derived
rows only for Opinions still PUBLISHED at the same revision.
"""

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, transaction

from opinions.application.participation import delete_opinion, edit_opinion, publish_opinion
from opinions.models import DiscussionState, Opinion, OpinionEmbedding

from .engine_rows import add_derived, derived_count

pytestmark = pytest.mark.django_db(transaction=True)


def _user(username):
    return get_user_model().objects.create_user(username=username, display_name="Ana Luz")


def _publish(user, story_id, value="SUPPORT"):
    opinion, _ = publish_opinion(
        author_id=user.pk,
        story_id=story_id,
        client_request_id=uuid4(),
        value=value,
        body=f"A reason from {user.username}.",
    )
    return opinion


def _lock_state(story_id):
    return DiscussionState.objects.select_for_update().get(story_id=story_id)


def _refresh_rows(story_id):
    """Inside a transaction holding the lock: add rows for unchanged PUBLISHED Opinions."""
    covered = set(OpinionEmbedding.objects.values_list("opinion_id", "opinion_revision"))
    for opinion in Opinion.objects.filter(story_id=story_id, state="PUBLISHED"):
        if (opinion.pk, opinion.revision) not in covered and not opinion_has_member(opinion):
            add_derived(opinion)


def opinion_has_member(opinion):
    return derived_count([opinion.pk]) > 0


def _in_thread(operation, pids):
    def run():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout='10s'")
                cursor.execute("SELECT pg_backend_pid()")
                pids.put(cursor.fetchone()[0])
            return operation()
        finally:
            connection.close()

    return run


def _wait_until_blocked_by_me(child_pid, future):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        owner_pid = cursor.fetchone()[0]
        deadline = monotonic() + 5
        while True:
            cursor.execute("SELECT pg_blocking_pids(%s)", [child_pid])
            if owner_pid in cursor.fetchone()[0]:
                return
            assert not future.done() and monotonic() < deadline, "the child never waited"
            sleep(0.01)


@pytest.fixture
def opinion(make_story):
    story, _ = make_story(941)
    author = _user("racing-author")
    return _publish(author, story.pk)


def test_delete_waiting_on_a_refresh_purges_the_rows_it_committed(opinion):
    pids = Queue()
    work = _in_thread(
        lambda: delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id), pids
    )
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            _lock_state(opinion.story_id)
            _refresh_rows(opinion.story_id)
            assert derived_count([opinion.pk]) == 2
            future = pool.submit(work)
            _wait_until_blocked_by_me(pids.get(timeout=5), future)
        assert future.result(timeout=10) is True
    assert derived_count([opinion.pk]) == 0
    assert DiscussionState.objects.get(story_id=opinion.story_id).refresh_state == "STALE"


def test_refresh_waiting_on_a_delete_writes_nothing_for_the_erased_opinion(opinion):
    pids = Queue()

    def refresh():
        with transaction.atomic():
            _lock_state(opinion.story_id)
            _refresh_rows(opinion.story_id)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)
            future = pool.submit(_in_thread(refresh, pids))
            _wait_until_blocked_by_me(pids.get(timeout=5), future)
        future.result(timeout=10)
    assert derived_count([opinion.pk]) == 0
    assert Opinion.objects.get(pk=opinion.pk).state == "DELETED"


def test_publish_waiting_on_a_refresh_leaves_the_state_stale(opinion):
    pids = Queue()
    newcomer = _user("racing-newcomer")
    work = _in_thread(lambda: _publish(newcomer, opinion.story_id, "OPPOSE"), pids)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            state = _lock_state(opinion.story_id)
            _refresh_rows(opinion.story_id)
            future = pool.submit(work)
            _wait_until_blocked_by_me(pids.get(timeout=5), future)
            state.refresh_state = "CURRENT"
            state.save(update_fields=["refresh_state", "updated_at"])
        future.result(timeout=10)
    assert DiscussionState.objects.get(story_id=opinion.story_id).refresh_state == "STALE"


def test_mixed_burst_on_one_story_finishes_without_deadlock(make_story):
    story, _ = make_story(942)
    authors = [_user(f"burst-{n}") for n in range(12)]
    published = [_publish(author, story.pk) for author in authors[:8]]
    actions = (
        [lambda a=a: _publish(a, story.pk, "PARTIAL") for a in authors[8:]]
        + [
            lambda o=o: edit_opinion(
                opinion_id=o.pk,
                author_id=o.author_id,
                value="OPPOSE",
                body="A changed reason.",
                expected_revision=1,
            )
            for o in published[:4]
        ]
        + [
            lambda o=o: delete_opinion(opinion_id=o.pk, author_id=o.author_id)
            for o in published[4:]
        ]
    )

    def refresh():
        for _ in range(5):
            with transaction.atomic():
                _lock_state(story.pk)
                _refresh_rows(story.pk)

    actions.append(refresh)
    barrier = Barrier(len(actions), timeout=10)

    def run(action):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout='10s'")
            barrier.wait()
            return action()
        finally:
            connection.close()

    started = monotonic()
    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(run, action) for action in actions]
        for future in futures:
            future.result(timeout=30)
    assert monotonic() - started < 30
    deleted = [o.pk for o in published[4:]]
    assert set(Opinion.objects.filter(pk__in=deleted).values_list("state", flat=True)) == {
        "DELETED"
    }
    assert derived_count(deleted) == 0
    assert DiscussionState.objects.get(story_id=story.pk).refresh_state == "STALE"
