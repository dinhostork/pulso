"""Operator commands of the Opinion Engine (#97): dry by default, no content unless asked."""

from io import StringIO

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from news.models import Story
from opinions import tasks
from opinions.application.discussion_refresh import refresh_discussion
from opinions.application.participation import delete_opinion
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    OpinionEmbedding,
    Perspective,
    PerspectiveLineage,
)
from semantic.ports import EmbeddingError, EmbeddingErrorKind

from .test_discussion_refresh import BRIDGE, OTHER, FailingProvider, publish
from .test_reports_api import staff

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("engine_integrity"),
]
APPLY = ("--apply", "--actor", "operator")


def run(command, *args):
    out = StringIO()
    call_command(command, *map(str, args), stdout=out)
    return out.getvalue()


def fields(line):
    return dict(part.split("=", 1) for part in line.split())


def row_counts():
    return {
        model._meta.label: model.objects.count()
        for model in apps.get_app_config("opinions").models.values()
    }


@pytest.fixture
def bridge(make_story):
    story, _ = make_story(981)
    opinions = [publish(story, f"bridge-{n}", body) for n, body in enumerate(BRIDGE[:3])]
    publish(story, "bridge-other", OTHER)
    return story, opinions


@pytest.fixture
def operator():
    """The account APPLY names."""

    return staff("operator")


@pytest.fixture
def queued(monkeypatch):
    calls = []
    monkeypatch.setattr(
        tasks.refresh_discussion, "apply_async", lambda **options: calls.append(options)
    )
    return calls


def fail(story):
    error = EmbeddingError(EmbeddingErrorKind.PROVIDER_FAILED, "no weights")
    assert refresh_discussion(story.pk, provider=FailingProvider(error)).outcome == (
        "provider_failed"
    )


# Safety ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        ("opinion_discussion", "--story"),
        ("opinion_discussion", "--show-content", "--story"),
        ("opinion_discussion_refresh", "--story"),
        ("opinion_discussion_refresh", "--sync", "--stale"),
        ("opinion_discussion_refresh", "--sync", "--failed"),
        ("opinion_discussion_reprocess", "--story"),
        ("opinion_integrity",),
    ],
)
def test_nothing_is_written_or_queued_without_apply(bridge, make_story, queued, command):
    story, _ = bridge
    refresh_discussion(story.pk)
    publish(story, "late", BRIDGE[3])
    failed, _ = make_story(982)
    publish(failed, "failed", OTHER)
    fail(failed)
    states = list(DiscussionState.objects.order_by("pk").values())
    before = row_counts()
    args = (*command, story.pk) if command[-1] == "--story" else command
    with CaptureQueriesContext(connection) as measured:
        run(*args)
    writes = ("INSERT", "UPDATE", "DELETE")
    assert not [q["sql"] for q in measured if q["sql"].lstrip().startswith(writes)]
    assert row_counts() == before
    assert list(DiscussionState.objects.order_by("pk").values()) == states
    assert queued == []


@pytest.mark.parametrize(
    "command",
    [("opinion_discussion_refresh", "--sync"), ("opinion_discussion_reprocess",)],
)
def test_apply_requires_an_active_staff_actor(bridge, command):
    story, _ = bridge
    before = row_counts()
    args = (*command, "--story", story.pk, "--apply")
    with pytest.raises(CommandError, match="requires --actor"):
        run(*args)
    for actor in ("missing", "bridge-0"):
        with pytest.raises(CommandError, match="existing active staff"):
            run(*args, "--actor", actor)
    assert row_counts() == before


@pytest.mark.parametrize(
    "command",
    ["opinion_discussion", "opinion_discussion_refresh", "opinion_discussion_reprocess"],
)
@pytest.mark.parametrize("story", ["0", "abc", "999999"])
def test_an_unknown_story_is_refused(command, story):
    with pytest.raises(CommandError):
        run(command, "--story", story)


def test_content_appears_only_on_request_and_never_in_logs(bridge, operator, queued, caplog):
    story, opinions = bridge
    with caplog.at_level("DEBUG", logger="pulso"):
        refresh_discussion(story.pk)
        plain = run("opinion_discussion", "--story", story.pk)
        plain += run("opinion_discussion_refresh", "--story", story.pk)
        plain += run("opinion_discussion_refresh", "--story", story.pk, "--sync", *APPLY)
        plain += run("opinion_discussion_reprocess", "--story", story.pk, *APPLY)
        plain += run("opinion_integrity")
        full = run("opinion_discussion", "--story", story.pk, "--show-content")
    terms = Perspective.objects.get().label_terms
    assert terms and not any(term in plain for term in terms)
    assert "opinion_id" not in plain and "rural" not in plain
    assert all(body in full for body in BRIDGE[:3]) and all(term in full for term in terms)
    assert "Ana Luz" not in full and "bridge-0" not in full
    logged = " ".join(str(vars(record)) for record in caplog.records)
    assert not any(word in logged for word in ("rural", "Ana Luz"))
    engine = [r for r in caplog.records if r.name == "pulso.opinions.engine"]
    assert {r.operation for r in engine} >= {
        "discussion_explain",
        "discussion_operator_refresh",
        "discussion_reprocess",
        "discussion_integrity",
    }
    for record in engine:
        assert not hasattr(record, "story_id") and not hasattr(record, "actor")


# Explain ---------------------------------------------------------------------


def test_explain_reports_recorded_state_and_live_counts(bridge, monkeypatch):
    story, opinions = bridge
    refresh_discussion(story.pk)
    monkeypatch.setattr(
        "opinions.application.discussion_refresh.group_opinions",
        lambda *_: pytest.fail("an explanation must not group"),
    )
    generation = DiscussionGeneration.objects.get()
    lineage = PerspectiveLineage.objects.get()
    lines = run("opinion_discussion", "--story", story.pk).splitlines()
    assert fields(lines[0])["refresh_state"] == "CURRENT"
    assert lines[1] == f"input_signature={generation.input_signature}"
    shown = fields(lines[2])
    assert (shown["matches_opinions"], shown["configured_keys"]) == ("yes", "yes")
    assert lines[4:8] == [
        f"model_key={generation.model_key}",
        f"clustering_key={generation.clustering_key}",
        f"labeler_key={generation.labeler_key}",
        "retired_lineages=0 retired_lineage_ids=-",
    ]
    assert lines[8:] == [
        "position=SUPPORT eligible=4 perspectives=1 unassigned=1",
        "position=OPPOSE eligible=0 perspectives=0 unassigned=0",
        "position=PARTIAL eligible=0 perspectives=0 unassigned=0",
        "position=UNDECIDED eligible=0 perspectives=0 unassigned=0",
        f"perspective={lineage.pk} position=SUPPORT members=3 built_members=3 "
        "visible=yes counterpoint=-",
    ]
    delete_opinion(opinion_id=opinions[0].pk, author_id=opinions[0].author_id)
    output = run("opinion_discussion", "--story", story.pk)
    assert "refresh_state=STALE" in output and "matches_opinions=no" in output
    assert "position=SUPPORT eligible=3 perspectives=0 unassigned=3" in output
    assert "members=2 built_members=3 visible=no" in output


def test_explain_lists_only_the_lineages_retired_by_the_last_generation(bridge):
    story, opinions = bridge
    refresh_discussion(story.pk)
    lineage = PerspectiveLineage.objects.get()
    delete_opinion(opinion_id=opinions[0].pk, author_id=opinions[0].author_id)
    refresh_discussion(story.pk)
    retired = f"retired_lineages=1 retired_lineage_ids={lineage.pk}"
    assert retired in run("opinion_discussion", "--story", story.pk)
    publish(story, "later", "Unrelated remark.")
    refresh_discussion(story.pk)
    assert "retired_lineages=0" in run("opinion_discussion", "--story", story.pk)


def test_explain_covers_missing_failed_and_reconfigured_discussions(bridge, settings):
    story, _ = bridge
    DiscussionState.objects.all().delete()
    output = run("opinion_discussion", "--story", story.pk)
    assert "refresh_state=MISSING" in output and "generation=none" in output
    refresh_discussion(story.pk)
    settings.OPINIONS_GROUPING_MAX_DISTANCE = 0.1
    output = run("opinion_discussion", "--story", story.pk)
    assert "matches_opinions=yes configured_keys=no" in output
    settings.OPINIONS_EMBEDDING_PROVIDER = "missing"
    refresh_discussion(story.pk)
    DiscussionState.objects.update(refresh_state="STALE")
    refresh_discussion(story.pk)
    output = run("opinion_discussion", "--story", story.pk)
    assert "refresh_state=FAILED attempts=1 refresh_error=provider_failed" in output
    assert "configured_keys=unknown" in output


# Refresh ---------------------------------------------------------------------


def test_failed_apply_recovers_a_story_once_the_provider_is_back(bridge, operator, monkeypatch):
    story, _ = bridge
    fail(story)
    fail(story)
    preview = run("opinion_discussion_refresh", "--failed")
    assert f"story_id={story.pk} refresh_state=FAILED attempts=2" in preview
    args = ("opinion_discussion_refresh", "--failed", "--sync", *APPLY)
    error = EmbeddingError(EmbeddingErrorKind.PROVIDER_FAILED, "no weights")
    with monkeypatch.context() as patch:
        patch.setattr(
            "opinions.application.discussion_refresh.configured_provider",
            lambda: FailingProvider(error),
        )
        with pytest.raises(CommandError, match="1 of 1 refreshes failed"):
            run(*args)
    assert DiscussionState.objects.get().attempts == 3
    output = run(*args)
    assert "mode=apply actor=operator selected=1" in output and "outcome=current" in output
    state = DiscussionState.objects.get()
    assert (state.refresh_state, state.attempts, state.refresh_error) == ("CURRENT", 0, "")


def test_stale_selects_what_the_sweep_would_without_waiting(bridge, make_story, settings):
    stale, _ = bridge
    others = {}
    for number, name in enumerate(("unmarked", "outdated", "failed", "archived"), start=983):
        others[name], _ = make_story(number)
        publish(others[name], name, OTHER)
    DiscussionState.objects.filter(story=others["unmarked"]).delete()
    refresh_discussion(others["outdated"].pk)
    DiscussionGeneration.objects.update(labeler_key="old@1")
    fail(others["failed"])
    Story.objects.filter(pk=others["archived"].pk).update(status=Story.Status.ARCHIVED)

    def selected(*args):
        lines = run("opinion_discussion_refresh", *args).splitlines()[1:]
        return [int(fields(line)["story_id"]) for line in lines]

    expected = [stale.pk, others["unmarked"].pk, others["outdated"].pk]
    assert selected("--stale") == expected
    assert selected("--stale", "--limit", 2) == expected[:2]
    assert selected("--failed") == [others["failed"].pk]
    settings.OPINIONS_EMBEDDING_PROVIDER = "missing"
    with pytest.raises(CommandError, match="Unknown embedding provider"):
        run("opinion_discussion_refresh", "--stale")


def test_apply_queues_even_while_automatic_refresh_is_off(bridge, operator, queued, settings):
    assert settings.OPINIONS_DISCUSSION_REFRESH_ENABLED is False
    story, _ = bridge
    output = run("opinion_discussion_refresh", "--stale", *APPLY)
    assert f"story_id={story.pk} outcome=queued" in output
    assert queued == [{"args": (story.pk,), "kwargs": {"trigger": "operator"}}]


def test_a_broker_failure_is_reported_without_its_text(bridge, operator, monkeypatch):
    def refuse(**options):
        raise ConnectionError("redis://secret@host")

    monkeypatch.setattr(tasks.refresh_discussion, "apply_async", refuse)
    with pytest.raises(CommandError, match="ConnectionError") as caught:
        run("opinion_discussion_refresh", "--stale", *APPLY)
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("limit", [0, 1001])
def test_the_limit_is_bounded(limit):
    with pytest.raises(CommandError, match="--limit"):
        run("opinion_discussion_refresh", "--stale", "--limit", limit)


# Reprocess -------------------------------------------------------------------


def test_reprocess_deletes_only_the_configured_models_vectors_of_the_story(
    bridge, make_story, operator
):
    story, opinions = bridge
    other, _ = make_story(987)
    publish(other, "elsewhere", OTHER)
    refresh_discussion(story.pk)
    refresh_discussion(other.pk)
    OpinionEmbedding.objects.create(
        opinion=opinions[0], opinion_revision=1, model_key="old:model@1", dimension=1, vector=[1.0]
    )
    generation = DiscussionGeneration.objects.get(story=story)
    assert "embeddings=4" in run("opinion_discussion_reprocess", "--story", story.pk)
    output = run("opinion_discussion_reprocess", "--story", story.pk, *APPLY)
    assert "embeddings=4" in output and "refresh=not_queued" in output
    assert OpinionEmbedding.objects.get(opinion__story=story).model_key == "old:model@1"
    assert OpinionEmbedding.objects.filter(opinion__story=other).count() == 1
    assert DiscussionState.objects.get(story=story).refresh_state == "STALE"
    # Readers keep the current generation until the refresh replaces it.
    assert DiscussionGeneration.objects.get(story=story, is_current=True) == generation
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.embedded_count) == ("current", 4)
    assert PerspectiveLineage.objects.filter(story=story).count() == 1


def test_reprocess_requests_one_refresh_when_automatic_refresh_is_on(
    bridge, operator, queued, settings
):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    output = run("opinion_discussion_reprocess", "--story", bridge[0].pk, *APPLY)
    assert "refresh=requested" in output
    assert [call["kwargs"] for call in queued] == [{"trigger": "operator"}]


def test_reprocess_refuses_an_archived_story(bridge, operator):
    story, _ = bridge
    refresh_discussion(story.pk)
    Story.objects.update(status=Story.Status.ARCHIVED)
    with pytest.raises(CommandError, match="does not accept participation"):
        run("opinion_discussion_reprocess", "--story", story.pk, *APPLY)
    assert OpinionEmbedding.objects.count() == 4
