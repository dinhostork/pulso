"""Phase 5 acceptance loop (#100): publish, refresh in the task, read, change, erase.

Opinions are published over HTTP and refreshed by the Celery task body, with
vectors recorded from the pinned local model. `test_discussion_celery_smoke.py`
covers the broker and a separate worker process. The corpus Story shows
grouping at a realistic size; the harbor scenario shows a counterpoint, which
no corpus Story forms.

`engine-loop.json` in the contract fixtures is this module's output, with
database IDs renumbered and times pinned; the mobile integration suite decodes
and renders it. Set `PULSO_WRITE_ENGINE_LOOP_FIXTURE=1` to rewrite it after an
intended change.
"""

import json
import logging
import os
import runpy
from collections import Counter
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from opinions import tasks
from opinions.application import embeddings
from opinions.models import (
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    Position,
)

from .loop_scenario import HARBOR, LoopEmbeddingProvider
from .opinion_corpus import _story_row, read_corpus
from .test_participation_api import make_client, publish
from .test_reports_api import staff

pytestmark = pytest.mark.django_db(transaction=True)

CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "opinion-engine"
FIXTURE = CONTRACTS / "engine-loop.json"
CHECK = runpy.run_path(str(CONTRACTS / "check.py"))
TIME = "2026-12-12T10:05:00Z"
CORPUS_STORY = "kelden-four-day-week"
TEACHERS = {"school-01", "school-02", "school-05"}
LEARNING = {"school-21", "school-22", "school-23", "school-24", "school-25"}
# Everything an engine record may carry beyond the standard LogRecord attributes.
LOG_FIELDS = {
    "operation",
    "outcome",
    "duration_ms",
    "count",
    "trigger",
    "attempt",
    "model_key",
    "clustering_key",
    "eligible_count",
    "embedded_count",
    "group_count",
    "unassigned_count",
    "unlabelled_count",
    "relation_count",
}
STANDARD_FIELDS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class Discussion:
    """One Story whose Opinions are published over HTTP, each by its own account."""

    def __init__(self, story, opinions):
        self.story = story
        self.users, self.clients, self.ids, self.bodies = {}, {}, {}, {}
        for name, position, body in opinions:
            self.users[name], self.clients[name] = make_client(name, f"Reader {len(self.ids) + 1}")
            response = publish(self.clients[name], story, value=position, body=body)
            assert response.status_code == 201, response.content
            self.ids[name], self.bodies[name] = response.json()["id"], body
        self.names = {pk: name for name, pk in self.ids.items()}
        _, self.reader = make_client(f"outsider-{story.pk}", "Outsider")

    def get(self, path, client=None, status=200):
        response = (client or self.reader).get(path)
        assert response.status_code == status, response.content
        assert response["Cache-Control"] == "private, no-store"
        return response.json()

    def pulse(self, client=None):
        """The Pulse, checked against the contract and against a fresh count."""

        body = self.get(f"/api/stories/{self.story.pk}/pulse", client)
        CHECK["validate"](body)
        CHECK["check_pulse"](body)
        counted = Counter(
            Position.objects.filter(story=self.story, state="ACTIVE").values_list(
                "value", flat=True
            )
        )
        assert {e["position"]: e["count"] for e in body["distribution"]} == {
            position: counted[position] for position in CHECK["POSITIONS"]
        }
        return body

    def perspective(self, perspective_id, client=None):
        body = self.get(f"/api/perspectives/{perspective_id}", client)
        CHECK["validate"](body)
        CHECK["check_perspective"](body)
        return body

    def members(self, perspective_id, client=None):
        page = self.get(f"/api/perspectives/{perspective_id}/opinions?limit=50", client)
        CHECK["validate"](page)
        return page

    def member_names(self, perspective_id):
        return {self.names[row["id"]] for row in self.members(perspective_id)["results"]}

    def changed(self, perspective_id):
        for suffix in ("", "/opinions"):
            body = self.get(f"/api/perspectives/{perspective_id}{suffix}", status=404)
            assert body["code"] == "perspective_changed"


def listed(pulse):
    """Every listed Perspective by ID."""

    return {i["id"]: i for entry in pulse["perspectives"]["by_position"] for i in entry["items"]}


@pytest.fixture
def worker(monkeypatch, settings):
    """Run the dispatched refresh tasks on demand; returns their distinct outcomes."""

    provider = LoopEmbeddingProvider()
    monkeypatch.setattr(embeddings, "_provider", lambda name: provider)
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    queue = []
    monkeypatch.setattr(
        tasks.refresh_discussion, "apply_async", lambda **options: queue.append(options)
    )

    def work():
        assert queue, "a write must have dispatched a refresh"
        outcomes = []
        while queue:
            options = queue.pop(0)
            result = tasks.refresh_discussion.run(*options["args"], **options["kwargs"])
            outcomes.append(result["outcome"])
        # Repeated deliveries of one input do nothing.
        assert outcomes == ["current"] + ["noop"] * (len(outcomes) - 1)

    return work


@pytest.fixture
def corpus_discussion(worker):
    story = next(s for s in read_corpus().stories if s.id == CORPUS_STORY)
    return Discussion(_story_row(1, story), [(o.id, o.position, o.body) for o in story.opinions])


@pytest.fixture
def harbor(worker, make_story):
    story, _ = make_story(1000)
    return Discussion(
        story, [(f"harbor-{n}", position, body) for n, (position, body) in enumerate(HARBOR)]
    )


def moderate(action, opinion_id):
    args = ["--opinion", opinion_id, "--reason", "OTHER", "--actor", "operator", "--apply"]
    call_command("opinion_moderate", action, *args, stdout=StringIO())


def integrity():
    out = StringIO()
    call_command("opinion_integrity", stdout=out)  # Raises on any error count.
    assert "current_with_signature_drift=0" in out.getvalue()


# The loop --------------------------------------------------------------------


def test_every_change_shows_at_once_and_survives_the_refresh(corpus_discussion, worker, caplog):
    caplog.set_level(logging.DEBUG, logger="pulso.opinions.engine")
    d = corpus_discussion
    staff()

    # Published, not refreshed: the count is live and the Perspectives are due.
    before = d.pulse()
    assert before["participant_count"] == 45 and before["percentages_shown"]
    assert before["perspectives"]["state"] == "UPDATING" and not listed(before)

    worker()
    pulse = d.pulse()
    assert pulse["perspectives"]["state"] == "CURRENT"
    groups = {frozenset(d.member_names(key)): key for key in listed(pulse)}
    assert set(groups) == {frozenset(TEACHERS), frozenset(LEARNING)}
    teachers, learning = groups[frozenset(TEACHERS)], groups[frozenset(LEARNING)]
    for key in groups.values():
        detail = d.perspective(key)
        assert 2 <= len(detail["label_terms"]) <= 4 and detail["counterpoint"] is None
        assert len(detail["representatives"]) == 3
    terms = {term for item in listed(pulse).values() for term in item["label_terms"]}

    def size():
        in_pulse = listed(d.pulse())[learning]["member_count"]
        assert in_pulse == d.perspective(learning)["member_count"]
        assert in_pulse == len(d.members(learning)["results"])
        return in_pulse

    # Edit: the old membership no longer counts; the new text is off this topic.
    elsewhere = next(o.body for o in read_corpus().opinions if o.story != CORPUS_STORY)
    response = d.clients["school-24"].patch(
        f"/api/opinions/{d.ids['school-24']}",
        {"expected_revision": 1, "position": "OPPOSE", "body": elsewhere},
        content_type="application/json",
    )
    assert response.status_code == 200
    d.bodies["school-24"] = elsewhere
    assert size() == 4 and d.pulse()["perspectives"]["state"] == "UPDATING"
    worker()
    assert d.member_names(learning) == LEARNING - {"school-24"}
    assert d.pulse()["perspectives"]["state"] == "CURRENT"

    # Remove and restore: hidden at once, and back at once while still grouped.
    removed = d.ids["school-22"]
    moderate("remove", removed)
    assert size() == 3 and "school-22" not in d.member_names(learning)
    assert removed not in {row["id"] for row in d.perspective(learning)["representatives"]}
    moderate("restore", removed)
    assert size() == 4
    # After a refresh without it, a restored Opinion waits for the next one.
    moderate("remove", removed)
    worker()
    assert d.member_names(learning) == LEARNING - {"school-24", "school-22"}
    moderate("restore", removed)
    assert size() == 3
    worker()
    assert d.member_names(learning) == LEARNING - {"school-24"}

    # Delete: below three members the Perspective is gone, before and after.
    assert d.clients["school-01"].delete(f"/api/opinions/{d.ids['school-01']}").status_code == 204
    del d.bodies["school-01"]
    d.changed(teachers)
    assert teachers not in listed(d.pulse())
    worker()
    d.changed(teachers)

    # Account erasure purges the derived rows with the text.
    call_command("account_delete", "--user", "school-23", "--apply", stdout=StringIO())
    del d.bodies["school-23"]
    assert size() == 3
    for model in (OpinionEmbedding, OpinionPerspective):
        assert not model.objects.filter(opinion_id=d.ids["school-23"]).exists()
    worker()
    assert d.member_names(learning) == {"school-21", "school-22", "school-25"}
    assert d.pulse()["participant_count"] == 43

    # The engine never wrote an Opinion's text.
    stored = dict(Opinion.objects.filter(state="PUBLISHED").values_list("pk", "body"))
    assert stored == {int(d.ids[name]): body for name, body in d.bodies.items()}
    integrity()

    records = [r for r in caplog.records if r.name == "pulso.opinions.engine"]
    assert {r.operation for r in records} >= {
        "discussion_mark",
        "discussion_refresh",
        "pulse_read",
        "perspective_read",
        "perspective_members_read",
    }
    for record in records:
        extra = {k: v for k, v in vars(record).items() if k not in STANDARD_FIELDS}
        assert set(extra) <= LOG_FIELDS, set(extra) - LOG_FIELDS
        texts = {str(v) for k, v in extra.items() if not k.endswith("_key")}
        assert not texts & (terms | set(d.bodies.values()))


def test_marks_change_neither_groups_nor_order(harbor, worker):
    worker()
    key = next(iter(listed(harbor.pulse())))
    order = [row["id"] for row in harbor.members(key)["results"]]
    representatives = [row["id"] for row in harbor.perspective(key)["representatives"]]
    for client in harbor.clients.values():
        client.put(f"/api/opinions/{order[-1]}/represents-me", {}, content_type="application/json")
    assert harbor.members(key)["results"][-1]["represents_count"] == len(HARBOR) - 1
    DiscussionState.objects.update(refresh_state="STALE")
    tasks.refresh_discussion.run(harbor.story.pk)
    assert [row["id"] for row in harbor.members(key)["results"]] == order
    assert [row["id"] for row in harbor.perspective(key)["representatives"]] == representatives


def test_the_tenth_participant_shows_percentages_and_counterpoints_link_both_ways(harbor, worker):
    worker()
    pulse = harbor.pulse()
    assert pulse["participant_count"] == 9 and not pulse["percentages_shown"]
    _, tenth = make_client("harbor-tenth")
    assert publish(tenth, harbor.story, value="PARTIAL", body=HARBOR[0][1]).status_code == 201
    assert harbor.pulse()["percentages_shown"]

    linked = {key: item for key, item in listed(pulse).items() if item["has_counterpoint"]}
    assert len(listed(pulse)) == 3 and len(linked) == 2
    for key, other in (tuple(linked), tuple(linked)[::-1]):
        detail = harbor.perspective(key)
        assert detail["counterpoint"]["id"] == other and detail["counterpoint_of"] == []

    # Losing one side hides the link at once.
    support = next(k for k, item in linked.items() if item["position"] == "SUPPORT")
    oppose = next(k for k in linked if k != support)
    staff()
    moderate("remove", harbor.ids["harbor-0"])
    harbor.changed(support)
    assert harbor.perspective(oppose)["counterpoint"] is None
    integrity()


def test_an_account_sees_only_its_own_viewer_data(harbor, worker):
    worker()
    author, other = harbor.clients["harbor-0"], harbor.clients["harbor-3"]
    mine, theirs = harbor.pulse(author), harbor.pulse(other)
    assert mine["viewer"]["position"] == "SUPPORT" and theirs["viewer"]["position"] == "OPPOSE"
    key = mine["viewer"]["perspective_id"]
    assert key and key != theirs["viewer"]["perspective_id"]
    assert harbor.pulse()["viewer"] == {"position": None, "perspective_id": None}
    assert harbor.perspective(key, author)["viewer"] == {"is_member": True}
    assert harbor.perspective(key, other)["viewer"] == {"is_member": False}
    shared = CHECK["shared"]
    assert shared(mine) == shared(theirs) == shared(harbor.pulse())
    assert shared(harbor.perspective(key, author)) == shared(harbor.perspective(key, other))
    assert shared(harbor.members(key, author)) == shared(harbor.members(key, other))
    assert "harbor-" not in json.dumps([mine, harbor.members(key, author)])  # usernames


# Contract evidence -----------------------------------------------------------


def assert_same_shape(live, documented, path="$"):
    """Every live object has exactly the documented keys, with compatible types.

    A null, or a list with nothing to compare with, fits any documented value.
    """

    if live is None or documented is None:
        return
    assert type(live) is type(documented), path
    if isinstance(live, dict):
        assert set(live) == set(documented), path
        for key in live:
            assert_same_shape(live[key], documented[key], f"{path}.{key}")
    elif isinstance(live, list) and documented:
        for index, item in enumerate(live):
            assert_same_shape(item, documented[0], f"{path}[{index}]")


def stable(document):
    """Renumber IDs in order of appearance, by kind, and pin times; nothing else changes."""

    numbers = {"story": {}, "opinion": {}, "perspective": {}}
    first = {"story": 45, "opinion": 1, "perspective": 301}

    def renamed(kind, value):
        known = numbers[kind]
        return known.setdefault(value, str(first[kind] + len(known)))

    def walk(value):
        if isinstance(value, list):
            return [walk(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if item is None:
                result[key] = None
            elif key == "id":
                result[key] = renamed("opinion" if "body" in value else "perspective", item)
            elif key == "perspective_id":
                result[key] = renamed("perspective", item)
            elif key == "story_id":
                result[key] = renamed("story", item)
            elif key.endswith("_at"):
                result[key] = TIME
            else:
                result[key] = walk(item)
        return result

    return walk(document)


def test_live_responses_match_the_documented_contract(corpus_discussion, harbor, worker):
    # Two discussions were dispatched; run each on its own.
    for d in (corpus_discussion, harbor):
        tasks.refresh_discussion.run(d.story.pk)
    documented = {
        name: json.loads((CONTRACTS / f"{name}.json").read_text())
        for name in ("pulse", "perspective", "perspective-members")
    }
    produced = {}
    for name, d, author in (
        ("corpus", corpus_discussion, "school-22"),
        ("harbor", harbor, "harbor-0"),
    ):
        client = d.clients[author]
        with CaptureQueriesContext(connection) as queries:
            live_pulse = d.get(f"/api/stories/{d.story.pk}/pulse", client)
        assert len(queries) <= 20
        key = live_pulse["viewer"]["perspective_id"]
        live = {
            "pulse": live_pulse,
            "perspective": d.perspective(key, client),
            "members": d.members(key, client),
        }
        assert_same_shape(live["pulse"], documented["pulse"])
        assert_same_shape(live["perspective"], documented["perspective"])
        assert_same_shape(live["members"], documented["perspective-members"])
        if (target := live["perspective"]["counterpoint"]) is not None:
            live["counterpoint"] = d.perspective(target["id"], client)
        produced[name] = live
    assert "counterpoint" in produced["harbor"] and "counterpoint" not in produced["corpus"]
    assert Perspective.objects.count() == 5

    produced = stable(produced)
    if os.environ.get("PULSO_WRITE_ENGINE_LOOP_FIXTURE") == "1":
        FIXTURE.write_text(json.dumps(produced, indent=2, ensure_ascii=False) + "\n")
    assert json.loads(FIXTURE.read_text()) == produced
