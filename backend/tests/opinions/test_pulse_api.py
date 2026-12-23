"""GET /api/stories/{id}/pulse (#87): contract, states, viewers, archived Stories and budgets."""

import json
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from news.models import Story
from opinions.application.pulse import active_position_counts
from opinions.models import Position

from .test_discussion_budgets import plan_nodes
from .test_participation_api import make_client

pytestmark = pytest.mark.django_db(transaction=True)

CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "opinion-engine"
ORDER = ("SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED")
# Measured without a generation: authentication, BEGIN, SET TRANSACTION, Story
# availability, grouped count, viewer Position, refresh state, current
# generation, eligible Opinions, COMMIT. Ceiling = measured + 2 (#87, #98).
MEASURED_QUERIES = 10
QUERY_CEILING = MEASURED_QUERIES + 2


def seed_positions(story, counts, *, state="ACTIVE", prefix="pulse"):
    """Bulk-create one account and Position per participant; `counts` is in ORDER."""

    values = [value for value, count in zip(ORDER, counts, strict=True) for _ in range(count)]
    users = get_user_model().objects.bulk_create(
        [
            get_user_model()(username=f"{prefix}-{story.pk}-{state}-{index}")
            for index in range(len(values))
        ]
    )
    now = timezone.now()
    Position.objects.bulk_create(
        [
            Position(
                user=user, story=story, value=value, state=state, declared_at=now, changed_at=now
            )
            for user, value in zip(users, values, strict=True)
        ]
    )
    return users


def own_position(story, user, value, state):
    now = timezone.now()
    Position.objects.create(
        user=user, story=story, value=value, state=state, declared_at=now, changed_at=now
    )


def pulse(client, story_id):
    return client.get(f"/api/stories/{story_id}/pulse")


def shape(document):
    """The document without its Perspectives, which `test_pulse_perspectives_api.py` covers."""

    document = json.loads(json.dumps(document))
    document.pop("perspectives", None)
    document["viewer"].pop("perspective_id", None)
    return document


@pytest.mark.parametrize(
    ("fixture", "counts", "viewer_value"),
    [
        ("pulse.json", (10, 7, 4, 2), "SUPPORT"),
        ("pulse-small.json", (4, 2, 1, 0), None),
        ("pulse-empty.json", (0, 0, 0, 0), None),
        ("pulse-updating.json", (6, 3, 2, 1), None),
    ],
)
def test_response_matches_the_contract_examples(make_story, fixture, counts, viewer_value):
    story, _ = make_story(87)
    viewer, client = make_client("pulse-viewer")
    if viewer_value is not None:
        counts = list(counts)
        counts[ORDER.index(viewer_value)] -= 1
        own_position(story, viewer, viewer_value, "ACTIVE")
    seed_positions(story, counts)
    expected = shape(json.loads((CONTRACTS / fixture).read_text()))
    expected["story_id"] = str(story.pk)

    response = pulse(client, story.pk)

    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    assert shape(response.json()) == expected


@pytest.mark.parametrize("size", [0, 1, 9, 10, 1000])
def test_small_sample_rule_and_exact_sums_at_each_size(make_story, size):
    story, _ = make_story(88)
    _, client = make_client("pulse-sizer")
    counts = [size // 4 + (1 if index < size % 4 else 0) for index in range(4)]
    seed_positions(story, counts)

    body = pulse(client, story.pk).json()

    assert body["participant_count"] == size
    assert [entry["position"] for entry in body["distribution"]] == list(ORDER)
    assert [entry["count"] for entry in body["distribution"]] == counts
    percents = [entry["percent"] for entry in body["distribution"]]
    if size < 10:
        assert body["percentages_shown"] is False and percents == [None] * 4
    else:
        assert body["percentages_shown"] is True and sum(percents) == 100


def test_suspended_and_withdrawn_positions_are_not_counted(make_story):
    story, _ = make_story(89)
    _, client = make_client("pulse-counter")
    seed_positions(story, (3, 0, 0, 0))
    seed_positions(story, (5, 0, 0, 0), state="SUSPENDED")
    seed_positions(story, (0, 4, 0, 0), state="WITHDRAWN")

    body = pulse(client, story.pk).json()

    assert body["participant_count"] == 3
    assert [entry["count"] for entry in body["distribution"]] == [3, 0, 0, 0]


def test_viewers_receive_identical_public_data(make_story):
    story, _ = make_story(90)
    first, first_client = make_client("pulse-first")
    second, second_client = make_client("pulse-second")
    seed_positions(story, (6, 3, 1, 1))
    own_position(story, first, "OPPOSE", "ACTIVE")

    first_body = pulse(first_client, story.pk).json()
    second_body = pulse(second_client, story.pk).json()

    assert first_body["viewer"] == {"position": "OPPOSE", "perspective_id": None}
    assert second_body["viewer"] == {"position": None, "perspective_id": None}
    first_body.pop("viewer"), second_body.pop("viewer")
    assert first_body == second_body


@pytest.mark.parametrize(
    ("state", "expected"),
    [("ACTIVE", "PARTIAL"), ("SUSPENDED", "PARTIAL"), ("WITHDRAWN", None), (None, None)],
)
def test_viewer_position_is_only_the_viewers_own_active_or_suspended_value(
    make_story, state, expected
):
    story, _ = make_story(91)
    viewer, client = make_client("pulse-own")
    seed_positions(story, (2, 2, 2, 2))
    if state is not None:
        own_position(story, viewer, "PARTIAL", state)

    assert pulse(client, story.pk).json()["viewer"] == {
        "position": expected,
        "perspective_id": None,
    }


def test_unknown_malformed_archived_and_memberless_stories(make_story):
    archived, _ = make_story(92, status=Story.Status.ARCHIVED)
    memberless = Story.objects.create(language="en")
    _, client = make_client("pulse-errors")

    for story_id, status, code in [
        ("999999999", 404, "story_not_found"),
        ("abc", 404, "story_not_found"),
        ("045", 404, "story_not_found"),
        (str(archived.pk), 410, "story_unavailable"),
        (str(memberless.pk), 410, "story_unavailable"),
    ]:
        response = pulse(client, story_id)
        assert (response.status_code, response.json()["code"]) == (status, code)
        assert response["Cache-Control"] == "private, no-store"


def test_authentication_is_required(make_story):
    story, _ = make_story(93)

    response = pulse(Client(), story.pk)

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"


def test_each_read_logs_operation_outcome_and_duration_without_ids(make_story, caplog):
    story, _ = make_story(94)
    archived, _ = make_story(95, status=Story.Status.ARCHIVED)
    _, client = make_client("pulse-logger")
    caplog.set_level("INFO", logger="pulso.opinions.engine")

    for story_id in (story.pk, 999999999, archived.pk):
        pulse(client, story_id)

    records = [r for r in caplog.records if r.name == "pulso.opinions.engine"]
    assert [(r.operation, r.outcome) for r in records] == [
        ("pulse_read", "ok"),
        ("pulse_read", "story_not_found"),
        ("pulse_read", "story_unavailable"),
    ]
    for record in records:
        assert isinstance(record.duration_ms, int)
        assert not {"story_id", "user_id", "viewer_id"} & set(record.__dict__)
        assert str(story.pk) not in record.getMessage()


def _measured(client, story_id):
    with CaptureQueriesContext(connection) as measured:
        response = pulse(client, story_id)
    assert response.status_code == 200
    return len(measured)


def test_query_count_is_constant_from_one_to_a_thousand_participants(make_story):
    small, _ = make_story(96)
    large, _ = make_story(97)
    viewer, client = make_client("pulse-budget")
    seed_positions(small, (1, 0, 0, 0))
    seed_positions(large, (400, 300, 200, 100))
    own_position(large, viewer, "SUPPORT", "ACTIVE")

    one, thousand = _measured(client, small.pk), _measured(client, large.pk)

    assert one == thousand == MEASURED_QUERIES
    assert thousand <= QUERY_CEILING


def test_grouped_count_uses_the_pulse_index(make_story):
    story, _ = make_story(98)
    other, _ = make_story(99)
    seed_positions(story, (400, 300, 200, 100))
    seed_positions(other, (250, 250, 250, 250), prefix="noise")
    with connection.cursor() as cursor:
        cursor.execute("VACUUM ANALYZE opinions_position")

    plan = plan_nodes(active_position_counts(story.pk))

    assert ("Index Only Scan", "opinions_position_pulse_idx") in {
        (node["Node Type"], node.get("Index Name")) for node in plan
    }
