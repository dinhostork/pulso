"""GET /api/perspectives/{id} (#98): contract, counterpoints, errors, logs and budget."""

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from rest_framework_simplejwt.tokens import AccessToken

from news.models import Story
from opinions.models import DiscussionState, PerspectiveLineage

from .discussion_scenario import contract_scenario, group, latest_lineage_id, participate
from .test_participation_api import make_client

pytestmark = pytest.mark.django_db(transaction=True)

# Measured: authentication, BEGIN, SET TRANSACTION, lineage, Story availability,
# refresh state, current generation, visible Perspectives, counterpoints,
# representatives, their reply and mark counts, the viewer's marks and reports,
# viewer membership, COMMIT. Ceiling = measured + 2 (#98).
MEASURED_QUERIES = 16
QUERY_CEILING = MEASURED_QUERIES + 2


def client_for(user):
    return Client(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")


def get(client, perspective_id):
    return client.get(f"/api/perspectives/{perspective_id}")


def detail(client, lineage):
    response = get(client, lineage.pk)
    assert response.status_code == 200
    return response.json()


def test_the_response_equals_the_contract_example_for_both_viewers(make_story):
    story, _ = make_story(310)
    scenario = contract_scenario(story)
    _, other = make_client("contract-other")
    url_id = scenario.names["id", "301"]

    response = get(client_for(scenario.viewer), url_id)

    assert response["Cache-Control"] == "private, no-store"
    assert response.json() == scenario.rename("perspective")
    assert get(other, url_id).json() == scenario.rename("perspective-viewer-b")


def test_a_mutual_counterpoint_is_listed_once(make_story):
    story, _ = make_story(311)
    _, client = make_client("mutual-reader")
    groups = participate(story, "SUPPORT", 3), participate(story, "OPPOSE", 3)
    support, oppose = group(story, *groups, links=[(0, 1), (1, 0)])

    for own, other in ((support, oppose), (oppose, support)):
        body = detail(client, own)
        assert body["counterpoint"]["id"] == str(other.pk)
        assert body["counterpoint"]["has_counterpoint"] is True
        assert "representative" not in body["counterpoint"]
        assert body["counterpoint_of"] == []


def test_incoming_links_that_are_not_mutual_are_listed_largest_first(make_story):
    """The current rule never makes them; the contract allows a later one to."""

    story, _ = make_story(312)
    _, client = make_client("incoming-reader")
    groups = [participate(story, "OPPOSE", 3)]
    groups += [participate(story, "SUPPORT", size) for size in (3, 5, 4, 3)]
    lineages = group(story, *groups, links=[(1, 0), (2, 0), (3, 0), (4, 0)])

    body = detail(client, lineages[0])

    assert body["counterpoint"] is None
    assert [ref["id"] for ref in body["counterpoint_of"]] == [
        str(lineages[index].pk) for index in (2, 3, 1)
    ]


def test_state_and_membership(make_story):
    story, _ = make_story(313)
    members = participate(story, "PARTIAL", 3)
    (outsider,) = participate(story, "PARTIAL", 1)
    (lineage,) = group(story, members)

    assert detail(client_for(members[1].author), lineage)["viewer"] == {"is_member": True}
    body = detail(client_for(outsider.author), lineage)
    assert (body["state"], body["viewer"]) == ("CURRENT", {"is_member": False})
    DiscussionState.objects.update(refresh_state="STALE")
    assert detail(client_for(outsider.author), lineage)["state"] == "UPDATING"


@pytest.mark.parametrize("suffix", ["", "/opinions"])
def test_errors_and_what_they_reveal(make_story, suffix):
    story, _ = make_story(314)
    archived, _ = make_story(315)
    _, client = make_client("error-reader")
    first, second = (participate(story, position, 3) for position in ("SUPPORT", "OPPOSE"))
    retired, kept = group(story, first, second)
    group(story, second, lineages=[kept])
    ungrouped = PerspectiveLineage.objects.create(story=make_story(316)[0], position="SUPPORT")
    lineages = group(
        archived, participate(archived, "SUPPORT", 3), participate(archived, "OPPOSE", 3)
    )
    group(archived, participate(archived, "PARTIAL", 3))
    Story.objects.filter(pk=archived.pk).update(status=Story.Status.ARCHIVED)

    for perspective_id, status, code in [
        (latest_lineage_id() + 1, 404, "perspective_not_found"),
        ("abc", 404, "perspective_not_found"),
        ("01", 404, "perspective_not_found"),
        (2**63, 404, "perspective_not_found"),
        (retired.pk, 404, "perspective_changed"),
        (ungrouped.pk, 404, "perspective_changed"),
        (latest_lineage_id(), 410, "story_unavailable"),
        (lineages[0].pk, 410, "story_unavailable"),  # Archived outranks changed.
    ]:
        response = client.get(f"/api/perspectives/{perspective_id}{suffix}")
        assert (response.status_code, response.json()["code"]) == (status, code)
        assert set(response.json()) == {"code", "detail"}
        assert response["Cache-Control"] == "private, no-store"
    assert client.get(f"/api/perspectives/{kept.pk}{suffix}").status_code == 200
    unauthenticated = Client().get(f"/api/perspectives/{kept.pk}{suffix}")
    assert unauthenticated.status_code == 401


def test_each_read_logs_its_outcome_without_ids(make_story, caplog):
    story, _ = make_story(317)
    _, client = make_client("log-reader")
    members = participate(story, "SUPPORT", 4)
    (lineage,) = group(story, members)
    caplog.set_level("INFO", logger="pulso.opinions.engine")
    cursor = client.get(f"/api/perspectives/{lineage.pk}/opinions", {"limit": 3}).json()[
        "next_cursor"
    ]
    group(story, members, lineages=[lineage])
    client.get(f"/api/perspectives/{lineage.pk}/opinions", {"limit": 3, "cursor": cursor})
    client.get(f"/api/perspectives/{lineage.pk}/opinions", {"cursor": "x"})
    get(client, lineage.pk)
    group(story, participate(story, "OPPOSE", 3))
    get(client, lineage.pk)

    records = [r for r in caplog.records if r.name == "pulso.opinions.engine"]
    assert [(r.operation, r.outcome) for r in records] == [
        ("perspective_members_read", "ok"),
        ("perspective_members_read", "generation_changed"),
        ("perspective_members_read", "invalid_cursor"),
        ("perspective_read", "ok"),
        ("perspective_read", "perspective_changed"),
    ]
    for record in records:
        assert isinstance(record.duration_ms, int)
        assert not {"story_id", "perspective_id", "lineage_id", "user_id"} & set(record.__dict__)


def test_query_count_does_not_depend_on_related_perspectives(make_story):
    small, _ = make_story(318)
    large, _ = make_story(319)
    _, client = make_client("budget-reader")
    pair = participate(small, "SUPPORT", 3), participate(small, "OPPOSE", 3)
    few = group(small, *pair, links=[(0, 1), (1, 0)])[0]
    groups = [participate(large, "SUPPORT", 60)]
    groups += [participate(large, "OPPOSE", 30) for _ in range(5)]
    links = [(0, 1), *((source, 0) for source in range(1, 6))]
    many = group(large, *groups, links=links)[0]

    counts = []
    for lineage, related in ((few, 1), (many, 4)):
        with CaptureQueriesContext(connection) as queries:
            body = detail(client, lineage)
        assert len([body["counterpoint"], *body["counterpoint_of"]]) == related
        counts.append(len(queries))
    assert counts == [MEASURED_QUERIES] * 2
    assert counts[1] <= QUERY_CEILING
