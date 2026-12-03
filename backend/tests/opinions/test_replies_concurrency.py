from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from django.db import connection, connections, transaction

from news.models import Story
from opinions.models import Opinion, Reply

from .test_discussion_api import reply_url
from .test_discussion_read import create_opinion
from .test_participation_api import make_client, publish
from .test_replies_api import post_reply

pytestmark = pytest.mark.django_db(transaction=True)


def race(left, right):
    gate = Barrier(2, timeout=8)

    def compete(operation):
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            gate.wait()
            return operation()

    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(compete, left)
        two = pool.submit(compete, right)
        return one.result(timeout=15), two.result(timeout=15)


def test_parent_delete_racing_reply_keeps_tombstone_or_rejects_create(make_story):
    story, _ = make_story(86)
    _, owner = make_client("parent")
    _, responder = make_client("responder")
    parent = Opinion.objects.get(pk=publish(owner, story).json()["id"])
    create, deleted = race(
        lambda: post_reply(responder, parent), lambda: owner.delete(f"/api/opinions/{parent.pk}")
    )
    assert deleted.status_code == 204
    assert Opinion.objects.get(pk=parent.pk).state == "DELETED"
    if create.status_code == 201:
        page = responder.get(reply_url(parent)).json()
        assert [row["id"] for row in page["results"]] == [create.json()["id"]]
        tombstone = responder.get(f"/api/opinions/{parent.pk}").json()
        assert tombstone["state"] == "DELETED" and tombstone["reply_count"] == 1
    else:
        assert create.status_code == 409 and create.json()["code"] == "opinion_not_open"
        assert not Reply.objects.exists()
    assert post_reply(responder, parent).json()["code"] == "opinion_not_open"


def test_concurrent_retry_inserts_only_one_reply(make_story):
    story, _ = make_story(87)
    owner, _ = make_client("parent")
    _, client = make_client("repeater")
    parent = create_opinion(story, owner)
    key = uuid4()
    one, two = race(
        lambda: post_reply(client, parent, key=key), lambda: post_reply(client, parent, key=key)
    )
    assert sorted([one.status_code, two.status_code]) == [200, 201]
    assert one.json()["id"] == two.json()["id"]
    assert Reply.objects.count() == 1


def test_create_waits_for_news_lock_and_returns_410_if_archived(make_story):
    story, _ = make_story(88)
    owner, _ = make_client("parent")
    _, client = make_client("waiting-responder")
    parent = create_opinion(story, owner)
    pid = Queue()

    def request():
        with connections["default"].temporary_connection() as cursor:
            cursor.execute("SET lock_timeout='10s'")
            cursor.execute("SELECT pg_backend_pid()")
            pid.put(cursor.fetchone()[0])
            return post_reply(client, parent)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            locked = Story.objects.select_for_update().get(pk=story.pk)
            future = pool.submit(request)
            participant_pid = pid.get(timeout=5)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                lock_owner = cursor.fetchone()[0]
                deadline = monotonic() + 5
                while True:
                    cursor.execute("SELECT pg_blocking_pids(%s)", [participant_pid])
                    if lock_owner in cursor.fetchone()[0]:
                        break
                    assert not future.done() and monotonic() < deadline
                    sleep(0.01)
            locked.status = Story.Status.ARCHIVED
            locked.save(update_fields=["status"])
        response = future.result(timeout=8)
    assert response.status_code == 410 and response.json()["code"] == "story_unavailable"
    assert not Reply.objects.exists()
