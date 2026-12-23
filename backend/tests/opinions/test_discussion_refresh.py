"""The discussion refresh (#94): one coherent generation per input, idempotently."""

from datetime import timedelta
from time import monotonic
from uuid import uuid4

import pytest
from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from news.models import Story
from opinions import tasks
from opinions.application import discussion_refresh as module
from opinions.application.discussion_refresh import RefreshOutcome, refresh_discussion
from opinions.application.embeddings import (
    configured_provider,
    generation_keys,
    grouping_parameters,
)
from opinions.application.moderation import remove_content, restore_content
from opinions.application.participation import delete_opinion, edit_opinion, publish_opinion
from opinions.application.replies import create_reply
from opinions.domain.generations import GenerationKeys, input_signature
from opinions.domain.grouping import OpinionVector, group_opinions
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
)
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.ports import EmbeddingError, EmbeddingErrorKind

from .opinion_corpus import load_corpus
from .recorded_embeddings import RecordedEmbeddingProvider
from .test_reports_api import staff

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("engine_integrity"),
]

# Close enough to group under the deterministic provider; the other two are not.
BRIDGE = (
    "The new bridge will cut travel times for rural families.",
    "The new bridge will cut travel times for many rural families.",
    "The new bridge will really cut travel times for rural families.",
    "The new bridge will cut travel times for all rural families.",
)
OTHER = "Maintenance money should go to schools first."


def user(username):
    return get_user_model().objects.create_user(username=username, display_name="Ana Luz")


def publish(story, username, body, value="SUPPORT"):
    opinion, _ = publish_opinion(
        author_id=user(username).pk,
        story_id=story.pk,
        client_request_id=uuid4(),
        value=value,
        body=body,
    )
    return opinion


def groups(story_id):
    """The current generation's member sets, by position."""

    return sorted(
        (
            perspective.position,
            tuple(sorted(perspective.memberships.values_list("opinion_id", flat=True))),
        )
        for perspective in Perspective.objects.filter(
            generation__story_id=story_id, generation__is_current=True
        )
    )


def state_of(story):
    return DiscussionState.objects.get(story_id=story.pk)


@pytest.fixture
def bridge(make_story):
    story, _ = make_story(951)
    opinions = [publish(story, f"bridge-{n}", body) for n, body in enumerate(BRIDGE[:3])]
    publish(story, "bridge-other", OTHER)
    return story, opinions


class FailingProvider:
    def __init__(self, error):
        self.identity = configured_provider().identity
        self.error = error

    def embed(self, texts):
        raise self.error


# Building a generation -------------------------------------------------------


def test_corpus_generations_equal_the_pure_grouping_on_the_same_vectors():
    loaded = load_corpus()
    provider = RecordedEmbeddingProvider()
    total = 0
    for story in loaded.corpus.stories:
        story_id = loaded.story_ids[story.id]
        result = refresh_discussion(story_id, provider=provider)
        assert result.outcome is RefreshOutcome.CURRENT
        assert result.eligible_count == result.embedded_count == len(story.opinions)
        created = dict(Opinion.objects.filter(story_id=story_id).values_list("pk", "created_at"))
        expected = group_opinions(
            [
                OpinionVector(
                    loaded.opinion_ids[opinion.id],
                    opinion.position,
                    provider.embed([opinion.body])[0],
                    created[loaded.opinion_ids[opinion.id]],
                )
                for opinion in story.opinions
            ],
            [],
            grouping_parameters(),
        )
        assert groups(story_id) == sorted(
            (str(group.position), tuple(sorted(group.member_ids))) for group in expected.groups
        )
        assert result.group_count == len(expected.groups)
        assert result.unassigned_count == sum(p.unassigned for p in expected.partitions)
        similarities = dict(
            OpinionPerspective.objects.filter(generation__story_id=story_id).values_list(
                "opinion_id", "similarity"
            )
        )
        assert similarities == {
            member.opinion_id: round(member.similarity, 6)
            for group in expected.groups
            for member in group.members
        }
        total += len(expected.groups)
    assert total > 0


def test_generation_rows_are_coherent(bridge):
    story, opinions = bridge
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.group_count, result.unassigned_count) == ("current", 1, 1)
    generation = DiscussionGeneration.objects.get(story=story)
    state = state_of(story)
    keys = GenerationKeys(generation.model_key, generation.clustering_key, generation.labeler_key)
    rows = Opinion.objects.filter(story=story).values_list("pk", "revision", "position")
    assert generation.is_current and generation.labeler_key == "keyterms:ctfidf@1"
    assert generation.input_signature == state.input_signature == input_signature(rows, keys)
    assert (state.refresh_state, state.refresh_error, state.attempts) == ("CURRENT", "", 0)
    assert state.refreshed_at is not None
    perspective = Perspective.objects.select_related("lineage").get(generation=generation)
    perspective.clean()
    assert perspective.member_count == 3
    assert perspective.lineage.retired_at is None
    members = OpinionPerspective.objects.filter(perspective=perspective)
    assert {m.opinion_id for m in members} == {opinion.pk for opinion in opinions}
    for member in members.select_related("perspective"):
        member.clean()
        assert member.opinion_revision == 1


def test_repeating_the_task_is_a_noop(bridge):
    story, _ = bridge
    assert tasks.refresh_discussion.run(story.pk)["outcome"] == "current"
    before = state_of(story).updated_at
    assert tasks.refresh_discussion.run(story.pk) == {
        "outcome": "noop",
        "eligible": 4,
        "embedded": 0,
        "groups": 0,
        "unassigned": 0,
    }
    assert DiscussionGeneration.objects.count() == 1
    assert state_of(story).updated_at == before


def test_a_new_member_keeps_the_lineage_and_embeds_only_what_is_missing(bridge):
    story, opinions = bridge
    refresh_discussion(story.pk)
    lineage = PerspectiveLineage.objects.get()
    fourth = publish(story, "bridge-fourth", BRIDGE[3])
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.embedded_count) == ("current", 1)
    assert PerspectiveLineage.objects.get() == lineage
    assert groups(story.pk) == [("SUPPORT", tuple(o.pk for o in [*opinions, fourth]))]


def test_an_edit_replaces_the_vector_of_the_old_revision(bridge):
    story, opinions = bridge
    refresh_discussion(story.pk)
    edit_opinion(
        opinion_id=opinions[0].pk,
        author_id=opinions[0].author_id,
        value="SUPPORT",
        body="Something else entirely, about parks.",
        expected_revision=1,
    )
    result = refresh_discussion(story.pk)
    assert (result.embedded_count, result.group_count) == (1, 0)
    assert OpinionEmbedding.objects.get(opinion=opinions[0]).opinion_revision == 2
    assert PerspectiveLineage.objects.get().retired_at is not None


def test_a_perspective_whose_members_were_all_erased_retires(bridge):
    story, opinions = bridge
    refresh_discussion(story.pk)
    for opinion in opinions:
        delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)
    assert not OpinionPerspective.objects.exists()
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.eligible_count, result.group_count) == ("current", 1, 0)
    assert PerspectiveLineage.objects.get().retired_at is not None
    assert groups(story.pk) == []


def test_a_discussion_with_no_eligible_opinion_gets_an_empty_generation(bridge):
    story, _ = bridge
    refresh_discussion(story.pk)
    for opinion in Opinion.objects.filter(story=story):
        delete_opinion(opinion_id=opinion.pk, author_id=opinion.author_id)
    assert refresh_discussion(story.pk).outcome == "current"
    assert state_of(story).refresh_state == "CURRENT"
    assert groups(story.pk) == []


def test_rebuilding_from_nothing_gives_the_same_groups_under_new_lineages(bridge):
    story, _ = bridge
    refresh_discussion(story.pk)
    before, old = groups(story.pk), PerspectiveLineage.objects.get().pk
    DiscussionGeneration.objects.all().delete()
    PerspectiveLineage.objects.all().delete()
    OpinionEmbedding.objects.all().delete()
    assert refresh_discussion(story.pk).outcome == "current"
    assert groups(story.pk) == before
    assert PerspectiveLineage.objects.get().pk > old


def test_only_the_configured_number_of_superseded_generations_is_kept(bridge):
    story, _ = bridge
    for number in range(5):
        publish(story, f"retained-{number}", f"Unrelated remark number {number}, {uuid4()}.")
        assert refresh_discussion(story.pk).outcome == "current"
    kept = DiscussionGeneration.objects.filter(story=story).order_by("pk")
    assert [g.is_current for g in kept] == [False, False, True]
    assert django_settings.OPINIONS_GENERATIONS_RETAINED == 2
    assert Perspective.objects.count() == 3
    # The one lineage lives through all of them.
    assert PerspectiveLineage.objects.get().retired_at is None


def test_replies_do_not_change_the_signature(bridge):
    story, opinions = bridge
    refresh_discussion(story.pk)
    signature = state_of(story).input_signature
    for number in range(5):
        create_reply(
            opinion_id=opinions[0].pk,
            author_id=user(f"replier-{number}").pk,
            client_request_id=uuid4(),
            body="A reply.",
        )
    DiscussionState.objects.update(refresh_state="STALE")
    refresh_discussion(story.pk)
    assert state_of(story).input_signature == signature


def test_removed_opinions_are_not_eligible(bridge):
    story, opinions = bridge
    remove_content(kind="opinion", target_id=opinions[0].pk, reason="SPAM", actor=staff())
    result = refresh_discussion(story.pk)
    assert (result.eligible_count, result.group_count) == (3, 0)
    assert not OpinionEmbedding.objects.filter(opinion=opinions[0]).exists()


def test_a_changed_generation_key_rebuilds_a_current_discussion(bridge, monkeypatch):
    story, _ = bridge
    refresh_discussion(story.pk)
    monkeypatch.setattr("opinions.domain.labels.KeyTermLabeler.key", "other@1")
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.embedded_count) == ("current", 0)
    current = DiscussionGeneration.objects.get(story=story, is_current=True)
    assert current.labeler_key == "other@1"
    assert PerspectiveLineage.objects.count() == 1


# Counterpoints ---------------------------------------------------------------


def test_opposite_perspectives_on_one_point_are_linked_both_ways(bridge):
    story, _ = bridge
    for number, body in enumerate(BRIDGE[1:]):
        publish(story, f"against-{number}", body, value="OPPOSE")
        publish(story, f"unsure-{number}", body, value="UNDECIDED")
    result = refresh_discussion(story.pk)
    assert (result.group_count, result.relation_count) == (3, 2)
    generation = DiscussionGeneration.objects.get(story=story)
    support, oppose, _ = Perspective.objects.filter(generation=generation).order_by("lineage_id")
    # New lineages get their IDs in group order, which the tie-break relies on.
    assert (support.position, oppose.position) == ("SUPPORT", "OPPOSE")
    first, second = PerspectiveRelation.objects.order_by("source__lineage_id")
    assert (first.source, first.target) == (support, oppose)
    assert (second.source, second.target) == (oppose, support)
    minimum = django_settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY
    for relation in (first, second):
        assert (relation.generation, relation.kind) == (generation, "COUNTERPOINT")
        assert minimum <= relation.similarity == round(first.similarity, 6) <= 1


def test_a_higher_minimum_rebuilds_without_the_link(bridge, settings):
    story, _ = bridge
    for number, body in enumerate(BRIDGE[1:]):
        publish(story, f"against-{number}", body, value="OPPOSE")
    assert refresh_discussion(story.pk).relation_count == 2
    settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY = 1.0
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.group_count, result.relation_count) == ("current", 2, 0)
    current = DiscussionGeneration.objects.get(story=story, is_current=True)
    assert not PerspectiveRelation.objects.filter(generation=current).exists()


# Skipping --------------------------------------------------------------------


def test_archived_and_unknown_stories_are_skipped(bridge):
    story, _ = bridge
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    assert refresh_discussion(story.pk).outcome == "skipped"
    assert state_of(story).refresh_state == "STALE"
    assert refresh_discussion(story.pk + 1000).outcome == "skipped"
    assert not DiscussionGeneration.objects.exists() and not OpinionEmbedding.objects.exists()


def test_a_discussion_without_a_state_row_is_refreshed(bridge):
    story, _ = bridge
    DiscussionState.objects.all().delete()
    assert refresh_discussion(story.pk).outcome == "current"
    assert state_of(story).refresh_state == "CURRENT"


# Superseded ------------------------------------------------------------------


@pytest.fixture
def dispatched(monkeypatch, settings):
    settings.OPINIONS_DISCUSSION_REFRESH_ENABLED = True
    calls = []
    monkeypatch.setattr(
        tasks.refresh_discussion, "apply_async", lambda **options: calls.append(options)
    )
    return calls


def before_persist(monkeypatch, action):
    """Run `action` once, between the computation and the persist transaction."""

    persist = module._persist
    pending = [action]

    def interposed(snapshot, result):
        if pending:
            pending.pop()()
        persist(snapshot, result)

    monkeypatch.setattr(module, "_persist", interposed)


def test_a_publish_before_persisting_supersedes_and_the_next_run_includes_it(
    bridge, monkeypatch, dispatched
):
    story, opinions = bridge
    late = []
    before_persist(monkeypatch, lambda: late.append(publish(story, "late", BRIDGE[3])))
    assert refresh_discussion(story.pk).outcome == "superseded"
    assert state_of(story).refresh_state == "STALE"
    assert not DiscussionGeneration.objects.exists()
    assert [call["kwargs"]["trigger"] for call in dispatched] == ["write", "superseded"]
    assert dispatched[1]["args"] == (story.pk,) and dispatched[1]["countdown"] == 20
    assert refresh_discussion(story.pk).outcome == "current"
    assert groups(story.pk) == [("SUPPORT", tuple(o.pk for o in [*opinions, *late]))]


def test_a_newer_generation_for_the_same_signature_supersedes_an_older_run(
    bridge, monkeypatch, dispatched
):
    """Remove, refresh, restore: the signature returns, but the generation it read is gone."""

    story, opinions = bridge
    refresh_discussion(story.pk)
    publish(story, "aba", BRIDGE[3])
    operator = staff()

    def remove_refresh_restore():
        target = {"kind": "opinion", "target_id": opinions[0].pk, "actor": operator}
        remove_content(reason="SPAM", **target)
        assert refresh_discussion(story.pk).outcome == "current"
        restore_content(reason="OTHER", **target)

    before_persist(monkeypatch, remove_refresh_restore)
    assert refresh_discussion(story.pk).outcome == "superseded"
    assert DiscussionGeneration.objects.count() == 2
    assert state_of(story).refresh_state == "STALE"
    assert refresh_discussion(story.pk).outcome == "current"
    assert len(groups(story.pk)[0][1]) == 4


def test_an_older_run_is_a_noop_once_another_covers_the_committed_input(bridge, monkeypatch):
    story, _ = bridge

    def newer_write_and_run():
        publish(story, "newer", BRIDGE[3])
        assert refresh_discussion(story.pk).outcome == "current"

    before_persist(monkeypatch, newer_write_and_run)
    assert refresh_discussion(story.pk).outcome == "noop"
    assert DiscussionGeneration.objects.count() == 1
    assert state_of(story).refresh_state == "CURRENT"


# Failure ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (EmbeddingError(EmbeddingErrorKind.PROVIDER_FAILED, "no weights"), "PROVIDER_FAILED"),
        (RuntimeError("a body that must not leak"), "PROVIDER_FAILED"),
        (TimeoutError(), "PROVIDER_UNAVAILABLE"),
    ],
)
def test_provider_failure_keeps_the_previous_generation(bridge, error, kind, caplog):
    story, _ = bridge
    refresh_discussion(story.pk)
    before = groups(story.pk)
    publish(story, "unembeddable", BRIDGE[3])
    with caplog.at_level("INFO", logger="pulso.opinions.engine"):
        for attempt in (1, 2):
            result = refresh_discussion(story.pk, provider=FailingProvider(error))
            assert (result.outcome, result.error_kind) == ("provider_failed", kind)
            state = state_of(story)
            assert (state.refresh_state, state.refresh_error) == ("FAILED", "provider_failed")
            assert state.attempts == result.attempt == attempt
    assert groups(story.pk) == before
    assert "must not leak" not in caplog.text
    recovered = refresh_discussion(story.pk)
    assert (recovered.outcome, recovered.attempt) == ("current", 3)
    assert (state_of(story).attempts, state_of(story).refresh_error) == (0, "")


def test_an_unknown_provider_name_is_a_provider_failure(bridge, settings):
    story, _ = bridge
    settings.OPINIONS_EMBEDDING_PROVIDER = "missing"
    assert refresh_discussion(story.pk).outcome == "provider_failed"
    assert state_of(story).refresh_state == "FAILED"


def test_any_other_failure_is_recorded_and_leaves_nothing_partial(bridge, monkeypatch):
    story, _ = bridge

    def broken(story_id):
        raise ValueError("pruning failed after the inserts")

    monkeypatch.setattr(module, "_prune_generations", broken)
    result = refresh_discussion(story.pk)
    assert (result.outcome, result.exception_class) == ("refresh_failed", "ValueError")
    state = state_of(story)
    assert (state.refresh_state, state.refresh_error) == ("FAILED", "refresh_failed")
    assert not DiscussionGeneration.objects.exists() and not PerspectiveLineage.objects.exists()


def test_a_failure_never_overwrites_a_newer_write(bridge, monkeypatch, dispatched):
    story, _ = bridge

    def write_then_fail(snapshot, vectors):
        publish(story, "during-failure", BRIDGE[3])
        raise ValueError("grouping failed")

    monkeypatch.setattr(module, "_group", write_then_fail)
    assert refresh_discussion(story.pk).outcome == "superseded"
    state = state_of(story)
    assert (state.refresh_state, state.attempts) == ("STALE", 0)
    assert dispatched[-1]["kwargs"] == {"trigger": "superseded"}


def test_a_worker_lost_after_embedding_leaves_the_state_stale_and_is_recovered(bridge, monkeypatch):
    story, _ = bridge
    refresh_discussion(story.pk)
    before = groups(story.pk)
    publish(story, "before-crash", BRIDGE[3])

    class WorkerLost(BaseException):
        """Like a killed process: no handler in the refresh sees it."""

    def lost(snapshot, vectors):
        raise WorkerLost

    with monkeypatch.context() as patch:
        patch.setattr(module, "_group", lost)
        with pytest.raises(WorkerLost):
            refresh_discussion(story.pk)
    assert groups(story.pk) == before
    assert state_of(story).refresh_state == "STALE"
    assert OpinionEmbedding.objects.count() == 5

    DiscussionState.objects.update(updated_at=timezone.now() - timedelta(minutes=3))
    queued = []
    with monkeypatch.context() as patch:
        patch.setattr(tasks.refresh_discussion, "apply_async", lambda **o: queued.append(o))
        assert tasks.reconcile_discussions.run() == {"dispatched": 1}
    assert tasks.refresh_discussion.run(*queued[0]["args"], **queued[0]["kwargs"]) == {
        "outcome": "current",
        "eligible": 5,
        "embedded": 0,
        "groups": 1,
        "unassigned": 1,
    }


# Observability and cost ------------------------------------------------------


def test_the_log_record_has_counts_and_keys_but_no_ids_or_content(bridge, caplog):
    import json
    import logging

    from config.logging import JsonLinesFormatter

    story, _ = bridge
    with caplog.at_level(logging.INFO, logger="pulso.opinions.engine"):
        tasks.refresh_discussion.run(story.pk, trigger="sweep")
    record = next(r for r in caplog.records if r.getMessage() == "discussion_refresh")
    emitted = json.loads(JsonLinesFormatter().format(record))
    assert isinstance(emitted.pop("duration_ms"), int)
    for field in ("timestamp", "level", "logger", "message"):
        emitted.pop(field)
    assert emitted == {
        "operation": "discussion_refresh",
        "outcome": "current",
        "trigger": "sweep",
        "attempt": 1,
        "eligible_count": 4,
        "embedded_count": 4,
        "group_count": 1,
        "unassigned_count": 1,
        "unlabelled_count": 0,
        "relation_count": 0,
        "model_key": configured_provider().identity.model_key,
        "clustering_key": generation_keys(configured_provider().identity).clustering_key,
    }


def test_embeddings_are_requested_in_batches_of_at_most_32(make_story):
    story, _ = make_story(952)
    for number in range(35):
        publish(story, f"batch-{number}", f"Remark {number} about topic {uuid4()}.")
    sizes = []

    class Recording:
        identity = configured_provider().identity

        def embed(self, texts):
            sizes.append(len(texts))
            return configured_provider().embed(texts)

    assert refresh_discussion(story.pk, provider=Recording()).outcome == "current"
    assert sizes == [32, 3]


def test_a_thousand_embedded_opinions_refresh_within_ten_seconds(make_story):
    story, _ = make_story(953)
    users = get_user_model().objects.bulk_create(
        get_user_model()(username=f"load-{n}", display_name="Ana Luz") for n in range(1000)
    )
    now = timezone.now()
    Opinion.objects.bulk_create(
        Opinion(
            story=story,
            author=author,
            position="SUPPORT",
            body=f"Argument {n}.",
            state="PUBLISHED",
            client_request_id=uuid4(),
            state_changed_at=now,
        )
        for n, author in enumerate(users)
    )

    class LocalSized:
        """Vectors as long as the local model's, 25 near-identical per argument."""

        identity = LocalEmbeddingProvider.identity

        def embed(self, texts):
            return tuple(self.vector(int(text.split()[1].rstrip("."))) for text in texts)

        def vector(self, number):
            values = [0.0] * self.identity.dimension
            values[number // 25] = 1.0
            values[-1 - number % 25] = 0.1
            return tuple(values)

    provider = LocalSized()
    first = refresh_discussion(story.pk, provider=provider)
    assert (first.outcome, first.embedded_count) == ("current", 1000)
    DiscussionState.objects.update(refresh_state="STALE")
    started = monotonic()
    second = refresh_discussion(story.pk, provider=provider)
    assert monotonic() - started < 10
    assert (second.outcome, second.embedded_count) == ("current", 0)
    assert (second.group_count, second.unassigned_count) == (40, 0)
