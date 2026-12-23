"""GET /api/stories/{id}/pulse, its Perspectives (#98): contract, states, order and budget."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from opinions.models import DiscussionState, Opinion

from .discussion_scenario import contract_scenario, group, participate
from .test_participation_api import make_client
from .test_perspective_api import client_for

pytestmark = pytest.mark.django_db(transaction=True)

ORDER = ("SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED")
# Measured: authentication, BEGIN, SET TRANSACTION, Story availability, grouped
# Positions, viewer Position, refresh state, current generation, visible
# Perspectives, counterpoints, eligible Opinions, representatives, their reply
# and mark counts, the viewer's marks and reports, viewer membership, COMMIT.
# Ceiling = measured + 2 (#98).
MEASURED_QUERIES = 18
QUERY_CEILING = MEASURED_QUERIES + 2


def pulse(client, story):
    response = client.get(f"/api/stories/{story.pk}/pulse")
    assert response.status_code == 200
    return response.json()


def test_the_response_equals_the_contract_example_for_both_viewers(make_story):
    story, _ = make_story(300)
    scenario = contract_scenario(story)
    _, other = make_client("contract-other")

    assert pulse(client_for(scenario.viewer), story) == scenario.rename("pulse")
    assert pulse(other, story) == scenario.rename("pulse-viewer-b")


@pytest.mark.parametrize(
    ("refresh_state", "expected"),
    [("CURRENT", "CURRENT"), ("STALE", "UPDATING"), ("FAILED", "UPDATING")],
)
def test_the_previous_generation_is_served_while_a_refresh_is_due(
    make_story, refresh_state, expected
):
    story, _ = make_story(301)
    _, client = make_client("state-reader")
    group(story, participate(story, "SUPPORT", 3), state=refresh_state)

    perspectives = pulse(client, story)["perspectives"]

    assert perspectives["state"] == expected
    assert perspectives["generated_at"].endswith("Z")
    assert len(perspectives["by_position"][0]["items"]) == 1


@pytest.mark.parametrize(
    ("opinions", "refresh_state", "expected"),
    [(0, None, "CURRENT"), (2, None, "UPDATING"), (2, "STALE", "UPDATING")],
)
def test_a_story_without_a_generation_has_empty_perspectives(
    make_story, opinions, refresh_state, expected
):
    story, _ = make_story(302)
    _, client = make_client("ungrouped-reader")
    participate(story, "OPPOSE", opinions)
    if refresh_state:
        DiscussionState.objects.create(story=story, refresh_state=refresh_state)

    body = pulse(client, story)

    assert body["perspectives"] == {
        "state": expected,
        "generated_at": None,
        "by_position": [
            {
                "position": position,
                "items": [],
                "more_count": 0,
                "unassigned_count": opinions if position == "OPPOSE" else 0,
            }
            for position in ORDER
        ],
    }
    assert body["viewer"] == {"position": None, "perspective_id": None}


def test_the_largest_perspectives_are_listed_and_the_rest_are_counted(make_story):
    story, _ = make_story(303)
    sizes = (3, 5, 4, 3, 6, 3, 3)
    members = [participate(story, "SUPPORT", size) for size in sizes]
    participate(story, "SUPPORT", 2)
    lineages = group(story, *members)
    hidden = client_for(members[6][0].author)

    body = pulse(hidden, story)

    support = body["perspectives"]["by_position"][0]
    assert [item["member_count"] for item in support["items"]] == [6, 5, 4, 3, 3]
    expected = [lineages[index].pk for index in (4, 1, 2, 0, 3)]  # Ties by lineage ID.
    assert [item["id"] for item in support["items"]] == [str(pk) for pk in expected]
    # Only Opinions in no Perspective: members of the two unlisted ones are not among them.
    assert (support["more_count"], support["unassigned_count"]) == (2, 2)
    assert body["viewer"]["perspective_id"] == str(lineages[6].pk)


def test_an_empty_label_is_served_as_an_empty_list(make_story):
    story, _ = make_story(304)
    _, client = make_client("label-reader")
    group(story, participate(story, "SUPPORT", 3), terms=())
    (item,) = pulse(client, story)["perspectives"]["by_position"][0]["items"]
    assert (item["label_terms"], item["label_kind"]) == ([], "SYSTEM_KEY_TERMS")


def measured(client, story):
    with CaptureQueriesContext(connection) as queries:
        pulse(client, story)
    return len(queries)


def test_query_count_does_not_depend_on_perspectives_or_members(make_story):
    small, _ = make_story(305)
    large, _ = make_story(306)
    viewer, client = make_client("budget-reader")
    group(small, *(participate(small, position, 3) for position in ORDER))
    groups = [participate(large, position, 40) for position in ORDER for _ in range(5)]
    group(large, *groups, links=[(0, 5), (5, 0), (1, 6), (6, 1)])
    participate(large, "SUPPORT", 1, authors=[viewer])

    one, many = measured(client, small), measured(client, large)

    assert Opinion.objects.filter(story=large).count() == 801
    assert one == many == MEASURED_QUERIES
    assert many <= QUERY_CEILING
