"""Opinion Engine schema (#88): PostgreSQL invariants, cascades and cross-row guards."""

import math
import uuid

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from news.models import Story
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

pytestmark = pytest.mark.django_db

SIGNATURE = "a" * 64
ENGINE_MODELS = (
    OpinionEmbedding,
    DiscussionState,
    DiscussionGeneration,
    PerspectiveLineage,
    Perspective,
    OpinionPerspective,
    PerspectiveRelation,
)


def _opinion(story, author, position="SUPPORT"):
    return Opinion.objects.create(
        story=story,
        author=author,
        position=position,
        body="A reason",
        state="PUBLISHED",
        client_request_id=uuid.uuid4(),
        state_changed_at=timezone.now(),
    )


def _generation(story, *, is_current=True):
    return DiscussionGeneration.objects.create(
        story=story,
        input_signature=SIGNATURE,
        model_key="deterministic:sha256-token-hash@1",
        clustering_key="cluster-v1",
        labeler_key="label-v1",
        is_current=is_current,
    )


@pytest.fixture
def engine():
    users = [get_user_model().objects.create_user(username=f"engine-{n}") for n in range(4)]
    story = Story.objects.create(language="en")
    other_story = Story.objects.create(language="en")
    opinions = [_opinion(story, user) for user in users[:3]]
    opposing = _opinion(story, users[3], "OPPOSE")
    generation = _generation(story)
    lineage = PerspectiveLineage.objects.create(story=story, position="SUPPORT")
    opposing_lineage = PerspectiveLineage.objects.create(story=story, position="OPPOSE")
    perspective = Perspective.objects.create(
        generation=generation,
        lineage=lineage,
        position="SUPPORT",
        label_terms=["harbor", "repairs"],
        member_count=3,
    )
    counter = Perspective.objects.create(
        generation=generation, lineage=opposing_lineage, position="OPPOSE", member_count=3
    )
    memberships = [
        OpinionPerspective.objects.create(
            perspective=perspective,
            generation=generation,
            opinion=opinion,
            opinion_revision=1,
            similarity=0.9 - index / 10,
            representative_rank=index + 1,
        )
        for index, opinion in enumerate(opinions)
    ]
    relation = PerspectiveRelation.objects.create(
        generation=generation,
        source=perspective,
        target=counter,
        kind="COUNTERPOINT",
        similarity=0.4,
    )
    embedding = OpinionEmbedding.objects.create(
        opinion=opinions[0],
        opinion_revision=1,
        model_key="deterministic:sha256-token-hash@1",
        dimension=3,
        vector=[0.1, 0.2, 0.3],
    )
    state = DiscussionState.objects.create(story=story, refresh_state="CURRENT")
    return {
        "story": story,
        "other_story": other_story,
        "opinions": opinions,
        "opposing": opposing,
        "generation": generation,
        "lineage": lineage,
        "opposing_lineage": opposing_lineage,
        "perspective": perspective,
        "counter": counter,
        "memberships": memberships,
        "relation": relation,
        "embedding": embedding,
        "state": state,
    }


def _defaults(model, data):
    builders = {
        OpinionEmbedding: lambda: dict(
            opinion=data["opposing"],
            opinion_revision=1,
            model_key="deterministic:sha256-token-hash@1",
            dimension=3,
            vector=[0.3, 0.2, 0.1],
        ),
        DiscussionState: lambda: dict(story=data["other_story"], refresh_state="STALE"),
        DiscussionGeneration: lambda: dict(
            story=data["story"],
            input_signature=SIGNATURE,
            model_key="deterministic:sha256-token-hash@1",
            clustering_key="cluster-v1",
            labeler_key="label-v1",
            is_current=False,
        ),
        PerspectiveLineage: lambda: dict(story=data["story"], position="PARTIAL"),
        Perspective: lambda: dict(
            generation=data["generation"],
            lineage=PerspectiveLineage.objects.create(story=data["story"], position="SUPPORT"),
            position="SUPPORT",
            label_terms=[],
            member_count=3,
        ),
        OpinionPerspective: lambda: dict(
            perspective=data["counter"],
            generation=data["generation"],
            opinion=data["opposing"],
            opinion_revision=1,
            similarity=0.5,
            representative_rank=None,
        ),
        PerspectiveRelation: lambda: dict(
            generation=data["generation"],
            source=data["counter"],
            target=data["perspective"],
            kind="COUNTERPOINT",
            similarity=0.4,
        ),
    }
    return builders[model]()


CASES = [
    (OpinionEmbedding, "embedding_revision_positive", {"opinion_revision": 0}),
    (OpinionEmbedding, "embedding_model_key_nonempty", {"model_key": ""}),
    (OpinionEmbedding, "embedding_dimension_range", {"dimension": 0}),
    (OpinionEmbedding, "embedding_dimension_range", {"dimension": 2001}),
    (OpinionEmbedding, "embedding_vector_matches_dimension", {"dimension": 4}),
    (OpinionEmbedding, "embedding_opinion_model_uniq", {"opinion": "embedded_opinion"}),
    (DiscussionState, "discussion_refresh_state_valid", {"refresh_state": "BAD"}),
    (DiscussionState, "discussion_signature_format", {"input_signature": "A" * 64}),
    (DiscussionState, "discussion_signature_format", {"input_signature": "a" * 63}),
    (DiscussionState, "discussion_signature_format", {"input_signature": "g" * 64}),
    (DiscussionState, "discussion_error_length", {"refresh_error": "x" * 513}),
    (DiscussionState, "discussion_attempts_nonnegative", {"attempts": -1}),
    (DiscussionGeneration, "generation_signature_format", {"input_signature": ""}),
    (DiscussionGeneration, "generation_model_key_nonempty", {"model_key": ""}),
    (DiscussionGeneration, "generation_clustering_key_nonempty", {"clustering_key": ""}),
    (DiscussionGeneration, "generation_labeler_key_nonempty", {"labeler_key": ""}),
    (DiscussionGeneration, "generation_one_current", {"is_current": True}),
    (PerspectiveLineage, "lineage_position_valid", {"position": "BAD"}),
    (Perspective, "perspective_position_valid", {"position": "BAD"}),
    (Perspective, "perspective_label_terms_shape", {"label_terms": ["t"] * 5}),
    (Perspective, "perspective_label_terms_shape", {"label_terms": {"term": "harbor"}}),
    (Perspective, "perspective_label_terms_shape", {"label_terms": "harbor"}),
    (Perspective, "perspective_member_count_min", {"member_count": 2}),
    (Perspective, "perspective_generation_lineage_uniq", {"lineage": "lineage"}),
    (OpinionPerspective, "membership_revision_positive", {"opinion_revision": 0}),
    (OpinionPerspective, "membership_similarity_range", {"similarity": 1.5}),
    (OpinionPerspective, "membership_similarity_range", {"similarity": -1.5}),
    (OpinionPerspective, "membership_similarity_range", {"similarity": math.nan}),
    (OpinionPerspective, "membership_rank_range", {"representative_rank": 0}),
    (OpinionPerspective, "membership_rank_range", {"representative_rank": 4}),
    (OpinionPerspective, "membership_generation_opinion_uniq", {"opinion": "member_opinion"}),
    (
        OpinionPerspective,
        "membership_perspective_rank_uniq",
        {"perspective": "perspective", "representative_rank": 1},
    ),
    (PerspectiveRelation, "relation_kind_valid", {"kind": "SUPPORTS"}),
    (PerspectiveRelation, "relation_similarity_range", {"similarity": 1.01}),
    (PerspectiveRelation, "relation_distinct_ends", {"target": "counter"}),
    (
        PerspectiveRelation,
        "relation_source_kind_uniq",
        {"source": "perspective", "target": "counter"},
    ),
]


def test_matrix_covers_every_declared_constraint():
    assert {f"opinions_{name}" for _, name, _ in CASES} == {
        constraint.name
        for model in ENGINE_MODELS
        for constraint in model._meta.constraints
        if isinstance(constraint, (models.CheckConstraint, models.UniqueConstraint))
    }


@pytest.mark.parametrize(("model", "constraint", "override"), CASES, ids=[row[1] for row in CASES])
def test_database_rejects_invalid_rows(engine, model, constraint, override):
    context = {
        **engine,
        "embedded_opinion": engine["opinions"][0],
        "member_opinion": engine["opinions"][1],
    }
    fields = _defaults(model, engine) | {
        key: context.get(value, value) if isinstance(value, str) else value
        for key, value in override.items()
    }
    # bulk_create skips save(), so only PostgreSQL stands between the row and the table.
    with pytest.raises(IntegrityError) as exc, transaction.atomic():
        model.objects.bulk_create([model(**fields)])
    assert exc.value.__cause__.diag.constraint_name == f"opinions_{constraint}"


def test_valid_rows_are_accepted(engine):
    for model in ENGINE_MODELS:
        model.objects.bulk_create([model(**_defaults(model, engine))])
    DiscussionState.objects.create(
        story=Story.objects.create(language="en"),
        refresh_state="FAILED",
        input_signature="0123456789abcdef" * 4,
        refresh_error="x" * 512,
        attempts=3,
    )


def test_superseded_generations_coexist_with_one_current(engine):
    _generation(engine["story"], is_current=False)
    _generation(engine["story"], is_current=False)
    _generation(engine["other_story"])

    assert DiscussionGeneration.objects.filter(story=engine["story"]).count() == 3
    assert DiscussionGeneration.objects.filter(is_current=True).count() == 2


def test_one_opinion_may_join_one_perspective_per_generation(engine):
    later = _generation(engine["story"], is_current=False)
    perspective = Perspective.objects.create(
        generation=later, lineage=engine["lineage"], position="SUPPORT", member_count=3
    )

    OpinionPerspective.objects.create(
        perspective=perspective,
        generation=later,
        opinion=engine["opinions"][0],
        opinion_revision=1,
        similarity=0.8,
    )

    assert OpinionPerspective.objects.filter(opinion=engine["opinions"][0]).count() == 2


def test_deleting_a_generation_cascades_to_its_rows_only(engine):
    engine["generation"].delete()

    assert not Perspective.objects.exists()
    assert not OpinionPerspective.objects.exists()
    assert not PerspectiveRelation.objects.exists()
    assert PerspectiveLineage.objects.count() == 2
    assert Opinion.objects.count() == 4
    assert Story.objects.filter(pk=engine["story"].pk).exists()
    assert OpinionEmbedding.objects.filter(pk=engine["embedding"].pk).exists()
    assert DiscussionState.objects.filter(pk=engine["story"].pk).exists()


def test_deleting_an_opinion_purges_its_embeddings_and_memberships(engine):
    engine["opinions"][0].delete()

    assert not OpinionEmbedding.objects.exists()
    assert OpinionPerspective.objects.count() == 2
    assert Perspective.objects.count() == 2


def test_deleting_a_perspective_cascades_to_relations_at_both_ends(engine):
    engine["counter"].delete()

    assert not PerspectiveRelation.objects.exists()
    assert Perspective.objects.filter(pk=engine["perspective"].pk).exists()


@pytest.mark.parametrize("referrer", ["state", "generation", "lineage"])
def test_story_is_protected_by_every_engine_reference(engine, referrer):
    story = Story.objects.create(language="en")
    if referrer == "state":
        DiscussionState.objects.create(story=story, refresh_state="STALE")
    elif referrer == "generation":
        _generation(story)
    else:
        PerspectiveLineage.objects.create(story=story, position="SUPPORT")

    with pytest.raises(ProtectedError):
        story.delete()


def test_a_lineage_in_use_is_protected(engine):
    with pytest.raises(ProtectedError):
        engine["lineage"].delete()


def test_perspective_keeps_its_lineages_position(engine):
    with pytest.raises(ValidationError) as exc:
        Perspective.objects.create(
            generation=engine["generation"],
            lineage=engine["opposing_lineage"],
            position="SUPPORT",
            member_count=3,
        )
    assert "position" in exc.value.message_dict


def test_perspective_lineage_belongs_to_the_generations_story(engine):
    lineage = PerspectiveLineage.objects.create(story=engine["other_story"], position="SUPPORT")

    with pytest.raises(ValidationError) as exc:
        Perspective.objects.create(
            generation=engine["generation"], lineage=lineage, position="SUPPORT", member_count=3
        )
    assert "lineage" in exc.value.message_dict


def test_membership_shares_its_perspectives_generation(engine):
    later = _generation(engine["story"], is_current=False)

    with pytest.raises(ValidationError) as exc:
        OpinionPerspective.objects.create(
            perspective=engine["perspective"],
            generation=later,
            opinion=engine["opposing"],
            opinion_revision=1,
            similarity=0.5,
        )
    assert "generation" in exc.value.message_dict


def test_settings_have_the_documented_defaults():
    assert settings.OPINIONS_PULSE_MIN_PARTICIPANTS == 10
    assert settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS == 3
    assert settings.OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD == 0.5
    assert settings.OPINIONS_PARTITION_MAX_OPINIONS == 1000
    assert settings.OPINIONS_GROUPING_CORRECTION == "none"
    assert settings.OPINIONS_GROUPING_MAX_DISTANCE == 0.24
    assert settings.OPINIONS_GENERATIONS_RETAINED == 2
    assert settings.OPINIONS_DISCUSSION_REFRESH_DELAY_SECONDS == 20
    assert settings.OPINIONS_PULSE_MAX_PERSPECTIVES_PER_POSITION == 5
    assert settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY == 0.84
