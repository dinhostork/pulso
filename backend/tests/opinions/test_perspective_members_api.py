"""GET /api/perspectives/{id}/opinions (#98): contract, order, cursors and budget."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from news.application.story_cursors import encode_cursor
from opinions.application.perspective_read import MEMBER_SCOPE, member_rows, visible_perspectives
from opinions.models import DiscussionGeneration, OpinionPerspective, Perspective

from .discussion_scenario import contract_scenario, group, participate
from .test_discussion_budgets import plan_nodes
from .test_participation_api import make_client
from .test_perspective_api import client_for

pytestmark = pytest.mark.django_db(transaction=True)

# Measured: authentication, BEGIN, SET TRANSACTION, lineage, Story availability,
# current generation, the visible Perspective, members, their reply and mark
# counts, the viewer's marks and reports, COMMIT. Ceiling = measured + 2 (#98).
MEASURED_QUERIES = 13
QUERY_CEILING = MEASURED_QUERIES + 2


def page(client, lineage, **params):
    return client.get(f"/api/perspectives/{lineage.pk}/opinions", params)


def ids(response):
    assert response.status_code == 200
    return [int(row["id"]) for row in response.json()["results"]]


def walk(client, lineage, limit):
    found, params = [], {"limit": limit}
    for _ in range(20):  # More pages than any test has: a cursor must advance.
        response = page(client, lineage, **params)
        found.append(ids(response))
        cursor = response.json()["next_cursor"]
        if cursor is None:
            return found
        params["cursor"] = cursor
    raise AssertionError("The cursor chain does not end.")


@pytest.fixture
def seven(make_story):
    """Seven members; the third to sixth are equally similar, so ties span pages."""

    story, _ = make_story(320)
    members = participate(story, "SUPPORT", 7)
    (lineage,) = group(story, members)
    OpinionPerspective.objects.filter(opinion__in=members[2:6]).update(similarity=0.123457)
    OpinionPerspective.objects.filter(opinion=members[6]).update(similarity=-0.5)
    return story, lineage, members


def test_the_response_equals_the_contract_example(make_story):
    story, _ = make_story(321)
    scenario = contract_scenario(story)
    url = f"/api/perspectives/{scenario.names['id', '301']}/opinions"
    response = client_for(scenario.viewer).get(url)
    assert response["Cache-Control"] == "private, no-store"
    assert response.json() == scenario.rename("perspective-members")


@pytest.mark.parametrize("limit", [1, 2, 3, 4, 7, 50])
def test_pages_follow_similarity_then_id_without_gaps_or_repeats(seven, limit):
    _, lineage, members = seven
    _, client = make_client("page-reader")
    pages = walk(client, lineage, limit)
    assert sum(pages, []) == [opinion.pk for opinion in members]
    assert all(len(found) == limit for found in pages[:-1])


def test_a_cursor_of_a_superseded_generation_is_refused(seven):
    story, lineage, members = seven
    _, client = make_client("generation-reader")
    cursor = page(client, lineage, limit=3).json()["next_cursor"]
    group(story, members, lineages=[lineage])
    response = page(client, lineage, limit=3, cursor=cursor)
    assert (response.status_code, response.json()["code"]) == (409, "generation_changed")
    assert len(ids(page(client, lineage, limit=3))) == 3


def test_a_cursor_is_bound_to_its_perspective_and_page_size(seven):
    story, lineage, members = seven
    _, client = make_client("cursor-reader")
    others = participate(story, "SUPPORT", 4)
    lineage, other = group(story, members, others)
    cursor = page(client, lineage, limit=3).json()["next_cursor"]

    def token(last, watermark="1"):
        return encode_cursor(
            scope=MEMBER_SCOPE,
            context=f"perspective:{lineage.pk}",
            page_size=3,
            watermark=("generation", watermark),
            last=last,
        )

    opinions = client.get(f"/api/stories/{story.pk}/opinions", {"limit": 3}).json()["next_cursor"]
    for target, params in [
        (other, {"limit": 3, "cursor": cursor}),
        (lineage, {"limit": 4, "cursor": cursor}),
        (lineage, {"limit": 3, "cursor": cursor[:-2]}),
        (lineage, {"limit": 3, "cursor": opinions}),
        (lineage, {"limit": 3, "cursor": token(("nan", "1"))}),
        (lineage, {"limit": 3, "cursor": token(("x", "1"))}),
        (lineage, {"limit": 3, "cursor": token(("0.5", "x"))}),
        (lineage, {"limit": 3, "cursor": token(("0.5", "1"), "x")}),
    ]:
        response = page(client, target, **params)
        assert (response.status_code, response.json()["code"]) == (400, "invalid_cursor")


def test_query_parameters_are_validated(seven):
    _, lineage, _ = seven
    _, client = make_client("query-reader")
    for query in ("limit=0", "limit=51", "limit=x", "position=SUPPORT", "limit=1&limit=2"):
        response = client.get(f"/api/perspectives/{lineage.pk}/opinions?{query}")
        assert (response.status_code, response.json()["code"]) == (400, "validation_error")


def test_query_count_is_constant_and_the_order_uses_its_index(make_story):
    story, _ = make_story(322)
    _, client = make_client("budget-reader")
    noise = [participate(story, "SUPPORT", 50) for _ in range(20)]
    lineage, *_ = group(story, participate(story, "SUPPORT", 60), *noise)
    counts = []
    for limit in (1, 50):
        with CaptureQueriesContext(connection) as queries:
            assert len(ids(page(client, lineage, limit=limit))) == limit
        counts.append(len(queries))
    assert counts == [MEASURED_QUERIES] * 2
    assert counts[1] <= QUERY_CEILING

    with connection.cursor() as cursor:
        cursor.execute("VACUUM ANALYZE opinions_opinionperspective")
    row = visible_perspectives(DiscussionGeneration.objects.get(story=story).pk).get(
        lineage_id=lineage.pk
    )
    assert row[0] == Perspective.objects.get(lineage=lineage).pk
    plan = plan_nodes(member_rows(row[0])[:21])
    assert "opinions_member_rank_idx" in {node.get("Index Name") for node in plan}
