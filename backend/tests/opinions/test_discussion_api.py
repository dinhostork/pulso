import json
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from news.application.story_cursors import encode_cursor
from news.models import Story
from opinions.application.discussion_read import OPINION_SCOPE
from opinions.models import ContentReport, Opinion, Reply, Representation

from .test_discussion_read import create_opinion, create_reply
from .test_participation_api import FIXTURES, make_client

pytestmark = pytest.mark.django_db(transaction=True)


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


def story_url(story):
    return f"/api/stories/{story.pk}/opinions"


def reply_url(opinion):
    return f"/api/opinions/{opinion.pk}/replies"


def without_viewer(page):
    return {
        **page,
        "results": [{k: v for k, v in row.items() if k != "viewer"} for row in page["results"]],
    }


def test_page_contract_visibility_and_private_decoration(make_story):
    story, _ = make_story(71)
    reader, client = make_client("private-reader", "Reader")
    other, other_client = make_client("private-other", "Other")
    author, author_client = make_client("private-author", "Ana Luz")
    reply_author, _ = make_client("private-reply", "Caio Vale")
    expected_page = fixture("opinion-page")
    expected_reply = fixture("reply-page")
    template = expected_page["results"][0]
    rows = []
    for num, data in reversed(list(enumerate(expected_page["results"]))):
        row_author = (
            None
            if data["state"] == "DELETED"
            else author
            if num == 0
            else make_client(f"private-author-{num}", "Ana Luz")[0]
        )
        row = create_opinion(
            story,
            row_author,
            position="PARTIAL",
            body=template["body"],
            state=data["state"],
            revision=data["revision"] or 1,
        )
        Opinion.objects.filter(pk=row.pk).update(
            created_at=data["created_at"], edited_at=data["edited_at"]
        )
        reply = create_reply(row, reply_author, body=expected_reply["results"][0]["body"])
        Reply.objects.filter(pk=reply.pk).update(
            created_at=expected_reply["results"][0]["created_at"]
        )
        if num == 0:
            replies = [row, reply]
        data.update(id=str(row.pk), story_id=str(story.pk))
        rows.insert(0, row)
    Representation.objects.create(opinion=rows[-1], user=reader, opinion_revision=1)
    for fields in [{"opinion": rows[0]}, {"reply": replies[1]}]:
        ContentReport.objects.create(
            reporter=other,
            reason="SPAM",
            target_revision=1,
            state="OPEN",
            body_snapshot="",
            **fields,
        )
    missing = create_opinion(story, None, state="DELETED")
    create_reply(missing, reply_author, state="REMOVED")
    result = client.get(story_url(story))
    assert result.status_code == 200
    assert result["Cache-Control"] == "private, no-store"
    assert result.json() == expected_page
    other_page = other_client.get(story_url(story)).json()
    assert without_viewer(other_page) == without_viewer(result.json())
    assert other_page["results"][0]["viewer"]["reported"]
    assert not other_page["results"][-1]["viewer"]["represents_me"]
    assert author_client.get(story_url(story)).json()["results"][0]["viewer"]["is_author"]
    assert (
        "private-author" not in result.content.decode()
        and "username" not in result.content.decode()
    )
    parent, reply = replies
    expected_reply["results"][0].update(id=str(reply.pk), opinion_id=str(parent.pk))
    assert client.get(reply_url(parent)).json() == expected_reply
    assert other_client.get(reply_url(parent)).json()["results"][0]["viewer"]["reported"]
    assert client.get(reply_url(rows[2])).status_code == 200
    assert client.get(reply_url(rows[2])).json()["results"][0]["state"] == "PUBLISHED"
    assert client.get(story_url(story), {"position": "PARTIAL"}).json()["results"] == [
        expected_page["results"][0],
        expected_page["results"][-1],
    ]
    assert client.get(story_url(story), {"position": "SUPPORT"}).json()["results"] == []


def test_cursor_order_watermark_holes_and_strict_scope(make_story):
    story, _ = make_story(72)
    other, _ = make_story(73)
    _, client = make_client("private-reader")
    authors = [make_client(f"writer-{i}")[0] for i in range(5)]
    opinions = [create_opinion(story, author) for author in authors[:4]]
    replies = [create_reply(opinions[-1], authors[-1]) for _ in range(4)]
    now = timezone.now()
    Opinion.objects.filter(story=story).update(created_at=now)
    Reply.objects.filter(opinion=opinions[-1]).update(created_at=now)
    first = client.get(story_url(story), {"limit": 1}).json()
    first_reply = client.get(reply_url(opinions[-1]), {"limit": 1}).json()
    assert first["results"][0]["id"] == str(opinions[-1].pk)
    assert first_reply["results"][0]["id"] == str(replies[0].pk)
    cursor = first["next_cursor"]
    assert cursor and first_reply["next_cursor"]
    for target, token, extra in [
        (story_url(story), cursor + "x", {}),
        (story_url(story), first_reply["next_cursor"], {}),
        (story_url(other), cursor, {}),
        (story_url(story), cursor, {"position": "SUPPORT"}),
        (reply_url(opinions[0]), first_reply["next_cursor"], {}),
    ]:
        response = client.get(target, {"limit": 1, "cursor": token, **extra})
        assert (response.status_code, response.json()["code"]) == (400, "invalid_cursor")
    expired = encode_cursor(
        scope=OPINION_SCOPE,
        context=f"story:{story.pk};position:*",
        page_size=1,
        watermark=(now.isoformat(), str(opinions[-1].pk)),
        last=(now.isoformat(), str(opinions[-1].pk)),
        now=now - timedelta(hours=25),
    )
    assert (
        client.get(story_url(story), {"limit": 1, "cursor": expired}).json()["code"]
        == "invalid_cursor"
    )

    create_opinion(story, authors[-1])
    create_reply(opinions[-1], authors[-1])
    Opinion.objects.filter(pk=opinions[2].pk).update(state="DELETED", position=None, body="")
    Reply.objects.filter(pk=replies[1].pk).update(state="REMOVED")

    def drain(url, cursor, chain_client):
        seen = []
        for _ in range(5):
            page = chain_client.get(url, {"limit": 1, "cursor": cursor}).json()
            seen.extend(int(item["id"]) for item in page["results"])
            cursor = page["next_cursor"]
            if cursor is None:
                return seen
        pytest.fail("Pagination did not terminate")

    # The cursor is public ordering, so the next page uses the new viewer's own flags.
    other_client = make_client("second-viewer")[1]
    assert drain(story_url(story), cursor, other_client) == [opinions[1].pk, opinions[0].pk]
    assert drain(reply_url(opinions[-1]), first_reply["next_cursor"], client) == [
        replies[2].pk,
        replies[3].pk,
    ]


def test_strict_query_errors_and_read_only_wiring(make_story, monkeypatch):
    story, _ = make_story(74)
    author, client = make_client("author")
    opinion = create_opinion(story, author)
    for name in ("publish_opinion", "edit_opinion", "delete_opinion"):
        monkeypatch.setattr(
            f"opinions.views.{name}", lambda **_: pytest.fail("GET called a write service")
        )
    assert (
        client.get(story_url(story)).status_code
        == client.get(reply_url(opinion)).status_code
        == 200
    )
    assert Client().get(story_url(story)).status_code == 401
    assert client.get(f"{story_url(story)}?limit=1&limit=2").status_code == 400
    for key, value in [("position", "wrong"), ("bogus", "x"), ("limit", "51"), ("limit", "0")]:
        assert key in client.get(story_url(story), {key: value}).json()["fields"]
    assert client.get("/api/stories/01/opinions").json()["code"] == "story_not_found"
    assert client.get("/api/opinions/01/replies").json()["code"] == "opinion_not_found"
    assert client.get("/api/stories/999999999/opinions").status_code == 404
    assert client.get("/api/opinions/999999999/replies").status_code == 404
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    for url in (story_url(story), reply_url(opinion)):
        response = client.get(url)
        assert response.status_code == 410 and response.json()["code"] == "story_unavailable"
        assert response["Cache-Control"] == "private, no-store"
