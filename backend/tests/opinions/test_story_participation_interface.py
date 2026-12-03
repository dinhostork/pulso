from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep

import pytest
from django.db import connection, connections, transaction

from news.application.story_read import (
    StoryNotFound,
    StoryUnavailable,
    lock_story_for_participation,
    story_participation_state,
)
from news.models import Story


@pytest.mark.django_db
def test_state_and_lock_check_story_lifecycle_and_membership(make_story):
    active, _ = make_story(1)
    archived, _ = make_story(2, status=Story.Status.ARCHIVED)
    empty = Story.objects.create(language="en")

    with transaction.atomic():
        assert story_participation_state(active.pk) == "AVAILABLE"
        assert lock_story_for_participation(active.pk) == active
        for story in (archived, empty):
            assert story_participation_state(story.pk) == "UNAVAILABLE"
            with pytest.raises(StoryUnavailable):
                lock_story_for_participation(story.pk)
        for read in (story_participation_state, lock_story_for_participation):
            with pytest.raises(StoryNotFound):
                read(0)


@pytest.mark.django_db(transaction=True)
def test_read_and_lock_require_caller_owned_transaction():
    for read in (story_participation_state, lock_story_for_participation):
        with pytest.raises(RuntimeError, match="caller-owned"):
            read(0)


@pytest.mark.django_db(transaction=True)
def test_participation_waits_for_refresh_to_commit_archive(make_story):
    story, _ = make_story(3)
    pid = Queue()

    def participant():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            with transaction.atomic():
                return lock_story_for_participation(story.pk)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            locked = Story.objects.select_for_update().get(pk=story.pk)
            future = pool.submit(participant)
            participant_pid = pid.get(timeout=5)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                lock_owner_pid = cursor.fetchone()[0]
                deadline = monotonic() + 5
                while True:
                    cursor.execute("SELECT pg_blocking_pids(%s)", [participant_pid])
                    if lock_owner_pid in cursor.fetchone()[0]:
                        break
                    assert not future.done(), "Participant did not wait for the refresh lock"
                    assert monotonic() < deadline, "PostgreSQL did not observe lock contention"
                    sleep(0.01)
            locked.status = Story.Status.ARCHIVED
            locked.save(update_fields=["status"])
        with pytest.raises(StoryUnavailable):
            future.result(timeout=5)
