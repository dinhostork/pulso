import json
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from opinions.application.discussion_read import mark_counts, opinion_rows, reply_counts
from opinions.models import Opinion, Reply, Representation

from .test_discussion_read import create_reply
from .test_participation_api import make_client

pytestmark = pytest.mark.django_db(transaction=True)


def seed_opinions(story, size):
    users = get_user_model().objects.bulk_create(
        [
            get_user_model()(username=f"bulk-writer-{i}", display_name=f"Reader {i}")
            for i in range(size)
        ]
    )
    opinions = Opinion.objects.bulk_create(
        [
            Opinion(
                story=story,
                author=user,
                position="SUPPORT" if i % 4 == 0 else "OPPOSE",
                state="PUBLISHED",
                client_request_id=uuid4(),
                body="An opinion.",
                state_changed_at=timezone.now(),
            )
            for i, user in enumerate(users)
        ]
    )
    return opinions, users


def get(client, url, limit):
    with CaptureQueriesContext(connection) as measured:
        response = client.get(url, {"limit": limit})
    assert response.status_code == 200
    return len(measured), response.json()


def test_query_budgets_are_constant_across_size_and_cardinality(make_story):
    story, _ = make_story(75)
    _, client = make_client("budget-reader")
    opinions, users = seed_opinions(story, 1000)
    pinned = opinions[-1]
    opinion_url, reply_url = (
        f"/api/stories/{story.pk}/opinions",
        f"/api/opinions/{pinned.pk}/replies",
    )
    before, one = get(client, opinion_url, 1)
    assert one["results"][0]["reply_count"] == one["results"][0]["represents_count"] == 0
    assert get(client, reply_url, 1)[1]["results"] == []
    Reply.objects.bulk_create(
        [
            Reply(
                opinion=pinned,
                author=user,
                state="PUBLISHED",
                client_request_id=uuid4(),
                body="A reply.",
                state_changed_at=timezone.now(),
            )
            for user in users
        ]
    )
    Representation.objects.bulk_create(
        [
            Representation(opinion=pinned, user=user, opinion_revision=1)
            for user in users
            if user.pk != pinned.author_id
        ]
        + [
            Representation(
                opinion=pinned, user_id=make_client("extra-mark")[0].pk, opinion_revision=1
            )
        ]
    )
    after, populated = get(client, opinion_url, 1)
    wide, fifty = get(client, opinion_url, 50)
    assert len(fifty["results"]) == 50
    assert (
        populated["results"][0]["reply_count"]
        == populated["results"][0]["represents_count"]
        == 1000
    )
    assert before == after == wide <= 12
    reply_before, one = get(client, reply_url, 1)
    reply_after, fifty = get(client, reply_url, 50)
    assert len(one["results"]) == 1 and len(fifty["results"]) == 50
    assert reply_before == reply_after <= 11
    # Compare one reply against 1,000 replies without changing the shape of a non-empty page.
    create_reply(opinions[0], users[1])
    assert get(client, f"/api/opinions/{opinions[0].pk}/replies", 1)[0] == reply_before


def nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def plan_nodes(query):
    return list(nodes(json.loads(query.explain(format="json"))[0]["Plan"]))


def test_explain_uses_registered_indexes(make_story):
    story, _ = make_story(76)
    opinions, users = seed_opinions(story, 1000)
    Reply.objects.bulk_create(
        [
            Reply(
                opinion=op,
                author=user,
                state="PUBLISHED",
                client_request_id=uuid4(),
                body="Reply",
                state_changed_at=timezone.now(),
            )
            for op, user in zip(opinions, users, strict=True)
        ]
    )
    Representation.objects.bulk_create(
        [
            Representation(opinion=op, user=user, opinion_revision=1)
            for op, user in zip(opinions, users[1:] + users[:1], strict=True)
        ]
    )
    with connection.cursor() as cursor:
        cursor.execute("VACUUM ANALYZE opinions_opinion")
        cursor.execute("VACUUM ANALYZE opinions_reply")
        cursor.execute("VACUUM ANALYZE opinions_representation")
    unfiltered = plan_nodes(opinion_rows(story.pk, None)[:21])
    filtered = plan_nodes(opinion_rows(story.pk, "SUPPORT")[:21])
    assert "opinions_story_time_idx" in {node.get("Index Name") for node in unfiltered}
    assert "opinions_story_pos_time_idx" in {node.get("Index Name") for node in filtered}
    for grouped, index in [
        (reply_counts([opinions[0].pk]), "opinions_reply_published_idx"),
        (mark_counts([opinions[0].pk]), "opinions_representation_opinion_user_uniq"),
    ]:
        assert ("Index Only Scan", index) in {
            (entry["Node Type"], entry.get("Index Name")) for entry in plan_nodes(grouped)
        }
