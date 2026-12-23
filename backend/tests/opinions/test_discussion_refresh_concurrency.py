"""Real races between the refresh and participation writes, on separate connections (#94)."""

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier, Event
from uuid import uuid4

import pytest
from django.db import connection, transaction

from news.models import Story
from opinions.application import discussion_refresh as module
from opinions.application.discussion_operations import reprocess_discussion
from opinions.application.discussion_refresh import refresh_discussion
from opinions.application.participation import delete_opinion, publish_opinion
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    PerspectiveLineage,
)

from .engine_rows import derived_count
from .test_discussion_concurrency import _in_thread, _wait_until_blocked_by_me
from .test_discussion_refresh import BRIDGE, groups, publish, user

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("engine_integrity"),
]


@pytest.fixture
def bridge(make_story):
    story, _ = make_story(971)
    return story, [publish(story, f"race-{n}", body) for n, body in enumerate(BRIDGE)]


def _delete(opinion):
    return delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)


def _paused(monkeypatch, name, *, after=False):
    """Pause `module.name` in the refresh thread; returns (reached, resume)."""

    original = getattr(module, name)
    reached, resume = Event(), Event()

    def pausing(*args):
        value = original(*args) if after else None
        if not reached.is_set():
            reached.set()
            assert resume.wait(timeout=10)
        return value if after else original(*args)

    monkeypatch.setattr(module, name, pausing)
    return reached, resume


def test_two_concurrent_runs_produce_one_generation(bridge, monkeypatch):
    story, _ = bridge
    barrier = Barrier(2, timeout=10)
    persist = module._persist

    def together(snapshot, result):
        barrier.wait()
        persist(snapshot, result)

    monkeypatch.setattr(module, "_persist", together)
    pids = Queue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        runs = [
            pool.submit(_in_thread(lambda: refresh_discussion(story.pk), pids)) for _ in range(2)
        ]
        outcomes = sorted(str(run.result(timeout=20).outcome) for run in runs)
    assert outcomes == ["current", "noop"]
    assert DiscussionGeneration.objects.count() == PerspectiveLineage.objects.count() == 1
    assert OpinionEmbedding.objects.count() == 4


@pytest.mark.parametrize("step", ["_store_vectors", "_persist"])
def test_a_delete_committed_before_a_write_step_leaves_no_derived_row(bridge, monkeypatch, step):
    story, opinions = bridge
    reached, resume = _paused(monkeypatch, step)
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(_in_thread(lambda: refresh_discussion(story.pk), Queue()))
        assert reached.wait(timeout=10)
        assert _delete(opinions[0])
        resume.set()
        assert run.result(timeout=20).outcome == "superseded"
    assert derived_count([opinions[0].pk]) == 0
    assert DiscussionState.objects.get().refresh_state == "STALE"
    assert refresh_discussion(story.pk).outcome == "current"
    assert derived_count([opinions[0].pk]) == 0
    assert groups(story.pk) == [("SUPPORT", tuple(o.pk for o in opinions[1:]))]


@pytest.mark.parametrize("step", ["_store_vectors", "_persist"])
def test_a_delete_waiting_on_a_write_step_purges_what_it_committed(bridge, monkeypatch, step):
    """The delete holds the Opinion and waits for DiscussionState while the step inserts."""

    story, opinions = bridge
    pids = Queue()
    original = getattr(module, step)
    deletes = []

    with ThreadPoolExecutor(max_workers=1) as pool:

        def racing(*args):
            if deletes:
                return original(*args)
            with transaction.atomic():
                DiscussionState.objects.select_for_update().get(story_id=story.pk)
                deletes.append(pool.submit(_in_thread(lambda: _delete(opinions[0]), pids)))
                _wait_until_blocked_by_me(pids.get(timeout=5), deletes[0])
                original(*args)
                assert derived_count([opinions[0].pk]) >= 1
            assert deletes[0].result(timeout=10) is True

        monkeypatch.setattr(module, step, racing)
        outcome = refresh_discussion(story.pk).outcome
    assert outcome == ("superseded" if step == "_store_vectors" else "current")
    assert derived_count([opinions[0].pk]) == 0
    assert DiscussionState.objects.get().refresh_state == "STALE"
    assert refresh_discussion(story.pk).outcome == "current"
    assert derived_count([opinions[0].pk]) == 0


def test_a_publish_between_snapshot_and_persist_is_included_by_the_next_run(bridge, monkeypatch):
    story, opinions = bridge
    reached, resume = _paused(monkeypatch, "snapshot_discussion", after=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(_in_thread(lambda: refresh_discussion(story.pk), Queue()))
        assert reached.wait(timeout=10)
        late = publish(story, "race-late", "The new bridge will cut travel times, rural families.")
        resume.set()
        assert run.result(timeout=20).outcome == "superseded"
    assert DiscussionState.objects.get().refresh_state == "STALE"
    assert refresh_discussion(story.pk).eligible_count == 5
    assert late.pk in groups(story.pk)[0][1]


def test_a_story_refresh_queued_behind_a_publish_does_not_deadlock_the_persist(bridge, monkeypatch):
    """News locks the Story FOR UPDATE while a publish holds it FOR SHARE.

    The publish waits for DiscussionState, which this refresh holds, and the
    refresh's inserts need FOR KEY SHARE on the same Story row.
    """

    story, _ = bridge
    newcomer = user("race-newcomer")
    pids = Queue()
    insert = module._insert_generation

    def write():
        return publish_opinion(
            author_id=newcomer.pk,
            story_id=story.pk,
            client_request_id=uuid4(),
            value="SUPPORT",
            body="Another reason.",
        )

    def lock_story():
        with transaction.atomic():
            return Story.objects.select_for_update().get(pk=story.pk).pk

    def is_waiting(pid):
        with connection.cursor() as cursor:
            cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
            return cursor.fetchone()[0] > 0

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = []

        def contended(*args):
            futures.append(pool.submit(_in_thread(write, pids)))
            _wait_until_blocked_by_me(pids.get(timeout=5), futures[0])
            futures.append(pool.submit(_in_thread(lock_story, pids)))
            news = pids.get(timeout=5)
            for _ in range(500):
                if is_waiting(news):
                    break
                Event().wait(0.01)
            else:
                pytest.fail("the Story refresh never waited")
            insert(*args)

        monkeypatch.setattr(module, "_insert_generation", contended)
        assert refresh_discussion(story.pk).outcome == "current"
        for future in futures:
            future.result(timeout=10)
    assert DiscussionState.objects.get().refresh_state == "STALE"
    assert Opinion.objects.filter(author=newcomer).exists()


@pytest.mark.parametrize("step", ["_stored_vectors", "_persist"])
def test_a_reprocess_during_a_refresh_is_not_lost(bridge, monkeypatch, step):
    """The signature is unchanged, so only the missing vectors reveal the reprocess (#97)."""

    story, _ = bridge
    reached, resume = _paused(monkeypatch, step)
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(_in_thread(lambda: refresh_discussion(story.pk), Queue()))
        assert reached.wait(timeout=10)
        assert reprocess_discussion(story.pk, apply=True).embedding_count == 4
        resume.set()
        assert run.result(timeout=20).outcome == "superseded"
    state = DiscussionState.objects.get()
    assert (state.refresh_state, state.attempts) == ("STALE", 0)
    assert not DiscussionGeneration.objects.exists()
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.embedded_count) == ("current", 4)
