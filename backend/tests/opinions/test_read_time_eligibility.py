"""Removals, deletions and edits show at once, before any refresh (#98)."""

import json

import pytest

from opinions.application.discussion_refresh import refresh_discussion
from opinions.application.moderation import remove_content, restore_content
from opinions.application.participation import delete_opinion, edit_opinion
from opinions.application.representation import represent
from opinions.models import DiscussionGeneration, PerspectiveLineage

from .discussion_scenario import group, participate, participate_elsewhere
from .test_discussion_refresh import BRIDGE, OTHER, publish
from .test_participation_api import make_client
from .test_perspective_api import client_for
from .test_reports_api import staff

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def linked(make_story):
    """SUPPORT with four members and OPPOSE with three, each the other's counterpoint."""

    story, _ = make_story(330)
    support, oppose = participate(story, "SUPPORT", 4), participate(story, "OPPOSE", 3)
    lineages = group(story, support, oppose, links=[(0, 1), (1, 0)])
    return story, support, oppose, lineages


def read(client, story, lineage):
    """The Pulse, the detail and the member IDs, as one reader sees them now."""

    pulse = client.get(f"/api/stories/{story.pk}/pulse").json()
    detail = client.get(f"/api/perspectives/{lineage.pk}")
    members = client.get(f"/api/perspectives/{lineage.pk}/opinions")
    return pulse, detail.json(), members.json()


def by_position(pulse, position):
    return next(e for e in pulse["perspectives"]["by_position"] if e["position"] == position)


def ids(opinions):
    return [str(opinion.pk) for opinion in opinions]


def remove(opinion):
    remove_content(kind="opinion", target_id=opinion.pk, reason="SPAM", actor=staff())


def delete(opinion):
    delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)


def reword(opinion, value=None):
    edit_opinion(
        opinion_id=opinion.pk,
        author_id=opinion.author_id,
        value=value or opinion.position,
        body="Now something else.",
        expected_revision=1,
    )


# (write, whether the Opinion still counts under its position)
@pytest.mark.parametrize(("write", "stays"), [(remove, 0), (delete, 0), (reword, 1)])
def test_a_lost_member_leaves_every_read_at_once(linked, write, stays):
    story, support, _, (lineage, _) = linked
    _, client = make_client("now-reader")
    generation = DiscussionGeneration.objects.get()

    write(support[0])
    pulse, detail, members = read(client, story, lineage)

    left = ids(support[1:])
    entry = by_position(pulse, "SUPPORT")
    assert (entry["items"][0]["member_count"], entry["unassigned_count"]) == (3, stays)
    assert entry["items"][0]["representative"]["id"] == left[0]
    assert detail["member_count"] == 3
    # The stored third representative stays third; nobody is promoted.
    assert [o["id"] for o in detail["representatives"]] == left[:2]
    assert [o["id"] for o in members["results"]] == left
    assert pulse["perspectives"]["state"] == detail["state"] == "UPDATING"
    assert DiscussionGeneration.objects.get() == generation
    own = client_for(support[0].author).get(f"/api/perspectives/{lineage.pk}").json()
    assert own["viewer"] == {"is_member": False}


def test_a_removed_body_is_nowhere(linked):
    story, support, _, (lineage, _) = linked
    _, client = make_client("body-reader")
    support[0].body = "A body to take down."
    support[0].save(update_fields=["body"])
    assert "take down" in json.dumps(read(client, story, lineage))
    remove(support[0])
    assert "take down" not in json.dumps(read(client, story, lineage))


def test_a_perspective_below_three_disappears_with_its_links(linked):
    story, support, oppose, (support_lineage, oppose_lineage) = linked
    _, client = make_client("below-reader")
    member = client_for(oppose[1].author)
    assert read(member, story, oppose_lineage)[0]["viewer"]["perspective_id"]

    remove(oppose[0])
    pulse, detail, members = read(member, story, oppose_lineage)

    assert detail["code"] == members["code"] == "perspective_changed"
    entry = by_position(pulse, "OPPOSE")
    assert (entry["items"], entry["more_count"], entry["unassigned_count"]) == ([], 0, 2)
    assert pulse["viewer"] == {"position": "OPPOSE", "perspective_id": None}
    pulse, detail, _ = read(client, story, support_lineage)
    assert by_position(pulse, "SUPPORT")["items"][0]["has_counterpoint"] is False
    assert (detail["counterpoint"], detail["counterpoint_of"]) == (None, [])

    restore_content(kind="opinion", target_id=oppose[0].pk, reason="OTHER", actor=staff("restorer"))
    _, detail, _ = read(client, story, support_lineage)
    assert detail["counterpoint"]["id"] == str(oppose_lineage.pk)


def test_every_representative_can_be_gone(make_story):
    story, _ = make_story(331)
    _, client = make_client("empty-reader")
    members = participate(story, "SUPPORT", 6)
    (lineage,) = group(story, members)
    for opinion in members[:3]:
        delete(opinion)
    pulse, detail, page = read(client, story, lineage)
    assert by_position(pulse, "SUPPORT")["items"][0]["representative"] is None
    assert (detail["representatives"], detail["member_count"]) == ([], 3)
    assert [o["id"] for o in page["results"]] == ids(members[3:])


def test_a_changed_position_counts_under_the_new_one_only(linked):
    story, support, _, (lineage, _) = linked
    _, client = make_client("moved-reader")
    reword(support[3], value="PARTIAL")
    pulse, _, _ = read(client, story, lineage)
    assert by_position(pulse, "SUPPORT")["unassigned_count"] == 0
    assert by_position(pulse, "PARTIAL")["unassigned_count"] == 1
    for entry, counted in zip(
        pulse["perspectives"]["by_position"], pulse["distribution"], strict=True
    ):
        listed = sum(item["member_count"] for item in entry["items"])
        assert listed + entry["unassigned_count"] == counted["count"]


def test_marks_never_change_representatives_or_order(linked):
    story, support, _, (lineage, _) = linked
    _, client = make_client("marks-reader")

    def order():
        pulse, detail, page = read(client, story, lineage)
        return (
            by_position(pulse, "SUPPORT")["items"][0]["representative"]["id"],
            [o["id"] for o in detail["representatives"]],
            [o["id"] for o in page["results"]],
        )

    before = order()
    for fan in participate_elsewhere(5):
        represent(opinion_id=support[3].pk, viewer_id=fan.pk)
    assert order() == before


def test_a_real_refresh_keeps_or_changes_the_public_id(make_story):
    story, _ = make_story(332)
    _, client = make_client("refresh-reader")
    for number, body in enumerate(BRIDGE[:3]):
        publish(story, f"real-{number}", body)
    publish(story, "real-other", OTHER)
    refresh_discussion(story.pk)
    lineage = PerspectiveLineage.objects.get()
    first = client.get(f"/api/perspectives/{lineage.pk}").json()
    assert (first["member_count"], first["state"]) == (3, "CURRENT")

    publish(story, "real-late", BRIDGE[3])
    assert client.get(f"/api/perspectives/{lineage.pk}").json()["member_count"] == 3
    refresh_discussion(story.pk)
    kept = client.get(f"/api/perspectives/{lineage.pk}").json()
    assert (kept["member_count"], kept["state"]) == (4, "CURRENT")
    assert kept["generated_at"] > first["generated_at"]

    # Five more on the same point: under half of the new group was in the old one.
    for number in range(5):
        publish(story, f"real-more-{number}", BRIDGE[number % 3])
    refresh_discussion(story.pk)
    response = client.get(f"/api/perspectives/{lineage.pk}")
    assert (response.status_code, response.json()["code"]) == (404, "perspective_changed")
