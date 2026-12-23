from io import StringIO
from time import monotonic

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from news.models import Story
from opinions.application.discussion_refresh import refresh_discussion
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveRelation,
    Position,
)

from .discussion_scenario import group, participate
from .engine_rows import MODEL_KEY
from .test_participation_api import make_client, publish


@pytest.mark.django_db
def test_integrity_command_handles_clean_and_inconsistent_states(make_story):
    story, _ = make_story(61)
    _, client = make_client("writer")
    assert publish(client, story).status_code == 201
    Story.objects.filter(pk=story.pk).update(status=Story.Status.ARCHIVED)
    out = StringIO()
    call_command("opinion_integrity", stdout=out)
    assert out.getvalue().splitlines() == [
        "active_without_published=0",
        "published_without_matching_active=0",
        "suspended_without_removed=0",
        "removed_without_matching_suspended=0",
        "open_report_empty_snapshot=0",
        "resolved_report_with_snapshot=0",
        "membership_of_deleted_opinion=0",
        "embedding_of_erased_opinion=0",
        "story_with_several_current_generations=0",
        "perspective_position_mismatch=0",
        "relation_between_invalid_positions=0",
        "archived_with_participation=1",
        "current_with_signature_drift=0",
    ]
    Position.objects.update(value="OPPOSE")
    out = StringIO()
    with pytest.raises(CommandError):
        call_command("opinion_integrity", stdout=out)
    assert "published_without_matching_active=1" in out.getvalue()


# Opinion Engine (#97) --------------------------------------------------------


def audit():
    """The printed counts, and whether the command exited with an error."""

    out = StringIO()
    try:
        call_command("opinion_integrity", stdout=out)
        failed = False
    except CommandError:
        failed = True
    lines = (line.split("=") for line in out.getvalue().splitlines())
    return {name: int(count) for name, count in lines}, failed


@pytest.fixture
def discussion(make_story):
    story, _ = make_story(62)
    support, oppose = participate(story, "SUPPORT", 3), participate(story, "OPPOSE", 3)
    undecided = participate(story, "UNDECIDED", 3)
    group(story, support, oppose, undecided, links=[(0, 1), (1, 0)])
    return story


def _drop_constraint(model, name):
    """Corruptions PostgreSQL refuses can only come from a lost constraint; rolled back."""

    constraint = next(c for c in model._meta.constraints if c.name == name)
    with connection.schema_editor() as editor:
        editor.remove_constraint(model, constraint)


def _deleted_opinion_keeps_rows(story):
    opinion = Opinion.objects.filter(story=story).first()
    Position.objects.filter(user=opinion.author, story=story).update(state="WITHDRAWN")
    Opinion.objects.filter(pk=opinion.pk).update(state="DELETED", body="", position=None)
    return opinion


def _membership_of_deleted(story):
    _deleted_opinion_keeps_rows(story)


def _embedding(opinion):
    OpinionEmbedding.objects.create(
        opinion=opinion, opinion_revision=1, model_key=MODEL_KEY, dimension=1, vector=[1.0]
    )


def _embedding_of_deleted(story):
    opinion = _deleted_opinion_keeps_rows(story)
    OpinionPerspective.objects.filter(opinion=opinion).delete()
    _embedding(opinion)


def _embedding_of_erased_author(story):
    opinion = _deleted_opinion_keeps_rows(story)
    OpinionPerspective.objects.filter(opinion=opinion).delete()
    _embedding(opinion)
    Opinion.objects.filter(pk=opinion.pk).update(author=None)


def _two_current_generations(story):
    _drop_constraint(DiscussionGeneration, "opinions_generation_one_current")
    generation = DiscussionGeneration.objects.get(story=story)
    generation.pk = None
    generation.save()


def _position_mismatch(story):
    # UNDECIDED has no relation here, so only the lineage check can notice.
    Perspective.objects.filter(position="UNDECIDED").update(position="PARTIAL")


def _relation(source, target):
    def corrupt(story):
        ends = {p.position: p for p in Perspective.objects.all()}
        PerspectiveRelation.objects.filter(source=ends[source]).delete()
        PerspectiveRelation.objects.create(
            generation=ends[source].generation,
            source=ends[source],
            target=ends[target],
            kind="COUNTERPOINT",
            similarity=0.9,
        )

    return corrupt


def _relation_within_one_position(story):
    support = Perspective.objects.get(position="SUPPORT")
    lineage = support.lineage
    lineage.pk = None
    lineage.save()
    twin = Perspective.objects.create(
        generation=support.generation, lineage=lineage, position="SUPPORT", member_count=3
    )
    PerspectiveRelation.objects.filter(source=support).update(target=twin)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("corrupt", "check"),
    [
        (_membership_of_deleted, "membership_of_deleted_opinion"),
        (_embedding_of_deleted, "embedding_of_erased_opinion"),
        (_embedding_of_erased_author, "embedding_of_erased_opinion"),
        (_two_current_generations, "story_with_several_current_generations"),
        (_position_mismatch, "perspective_position_mismatch"),
        (_relation("SUPPORT", "UNDECIDED"), "relation_between_invalid_positions"),
        (_relation("UNDECIDED", "OPPOSE"), "relation_between_invalid_positions"),
        (_relation_within_one_position, "relation_between_invalid_positions"),
    ],
)
def test_each_engine_corruption_fails_the_audit_under_its_own_name(discussion, corrupt, check):
    counts, failed = audit()
    assert not failed
    corrupt(discussion)
    counts, failed = audit()
    counts.pop("current_with_signature_drift")
    assert failed
    assert {name: count for name, count in counts.items() if count} == {check: 1}


@pytest.mark.django_db(transaction=True)
def test_signature_drift_is_informational_and_ignores_changed_settings(make_story, settings):
    stories = [make_story(number)[0] for number in (63, 64, 65)]
    for story in stories[:2]:
        participate(story, "SUPPORT", 2)
    for story in stories:
        assert refresh_discussion(story.pk).outcome == "current"
    settings.OPINIONS_GROUPING_MAX_DISTANCE = 0.1
    assert audit()[0]["current_with_signature_drift"] == 0
    participate(stories[0], "OPPOSE", 1)
    participate(stories[2], "OPPOSE", 1)
    counts, failed = audit()
    assert counts["current_with_signature_drift"] == 2 and not failed
    # A discussion known to be due is not drift.
    DiscussionState.objects.filter(story=stories[0]).update(refresh_state="STALE")
    assert audit()[0]["current_with_signature_drift"] == 1


@pytest.mark.django_db
def test_the_audit_is_fast_and_bounded_on_ten_thousand_opinions(
    make_story, django_assert_max_num_queries
):
    for number in range(10):
        story, _ = make_story(70 + number)
        support, oppose = participate(story, "SUPPORT", 500), participate(story, "OPPOSE", 500)
        group(story, support, oppose, links=[(0, 1), (1, 0)])
        OpinionEmbedding.objects.bulk_create(
            OpinionEmbedding(
                opinion=opinion,
                opinion_revision=1,
                model_key=MODEL_KEY,
                dimension=384,
                vector=[0.1] * 384,
            )
            for opinion in (*support, *oppose)
        )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    started = monotonic()
    with django_assert_max_num_queries(20):
        _, failed = audit()
    elapsed = monotonic() - started
    assert not failed
    assert elapsed < 10
