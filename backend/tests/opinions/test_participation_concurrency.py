from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from django.db import connection, connections, transaction

from news.models import Story
from opinions.models import Opinion, Position, PositionEvent

from .test_participation_api import edit, make_client, publish

pytestmark = pytest.mark.django_db(transaction=True)


def parallel(left, right):
    barrier = Barrier(2, timeout=8)

    def run(operation):
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            barrier.wait()
            response = operation()
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        result = [pool.submit(run, f) for f in (left, right)]
        return [job.result(timeout=15) for job in result]


def test_concurrent_first_publishes_hold_one_position(make_story):
    story, _ = make_story(51)
    _, client = make_client("same-author")
    response = parallel(lambda: publish(client, story), lambda: publish(client, story))
    assert sorted(code for code, _ in response) == [201, 409]
    assert next(data["code"] for code, data in response if code == 409) == "opinion_exists"
    assert Position.objects.count() == Opinion.objects.count() == PositionEvent.objects.count() == 1


def test_concurrent_edits_cannot_overwrite_each_other(make_story):
    story, _ = make_story(52)
    _, client = make_client("same-editor")
    oid = publish(client, story).json()["id"]
    url = f"/api/opinions/{oid}"
    result = parallel(
        lambda: edit(client, url, value="OPPOSE"), lambda: edit(client, url, value="PARTIAL")
    )
    assert sorted(code for code, _ in result) == [200, 409]
    assert next(data["code"] for code, data in result if code == 409) == "revision_conflict"
    assert (
        Position.objects.get().value
        == Opinion.objects.get().position
        == next(data["position"] for code, data in result if code == 200)
    )
    assert PositionEvent.objects.filter(kind="CHANGED").count() == 1


def test_concurrent_reuse_on_two_stories_rolls_back_conflict_position(make_story):
    first, _ = make_story(54)
    second, _ = make_story(55)
    _, client = make_client("shared-key")
    key = uuid4()
    result = parallel(lambda: publish(client, first, key), lambda: publish(client, second, key))
    assert sorted(code for code, _ in result) == [201, 409]
    assert next(data["code"] for code, data in result if code == 409) == "idempotency_conflict"
    assert Position.objects.count() == Opinion.objects.count() == PositionEvent.objects.count() == 1


def test_publish_waits_for_refresh_then_rejects_archived_story(make_story):
    story, _ = make_story(53)
    _, client = make_client("waiting-writer")
    pid = Queue()

    def request():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            return publish(client, story)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            locked = Story.objects.select_for_update().get(pk=story.pk)
            future = pool.submit(request)
            child_pid = pid.get(timeout=5)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                owner_pid = cursor.fetchone()[0]
                deadline = monotonic() + 5
                while True:
                    cursor.execute("SELECT pg_blocking_pids(%s)", [child_pid])
                    if owner_pid in cursor.fetchone()[0]:
                        break
                    assert not future.done() and monotonic() < deadline
                    sleep(0.01)
            locked.status = Story.Status.ARCHIVED
            locked.save(update_fields=["status"])
        response = future.result(timeout=8)
    assert response.status_code == 410 and response.json()["code"] == "story_unavailable"
    assert not Opinion.objects.exists() and not Position.objects.exists()
