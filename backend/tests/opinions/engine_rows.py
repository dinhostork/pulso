"""Derived Opinion Engine rows for write-path tests (#90): a stand-in for the refresh."""

from opinions.models import (
    DiscussionGeneration,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
)

MODEL_KEY = "deterministic:sha256-token-hash@1"


def _perspective(opinion) -> Perspective:
    generation, _ = DiscussionGeneration.objects.get_or_create(
        story_id=opinion.story_id,
        is_current=True,
        defaults={
            "input_signature": "a" * 64,
            "model_key": MODEL_KEY,
            "clustering_key": "cluster-test",
            "labeler_key": "label-test",
        },
    )
    existing = Perspective.objects.filter(generation=generation, position=opinion.position).first()
    if existing is not None:
        return existing
    lineage = PerspectiveLineage.objects.create(
        story_id=opinion.story_id, position=opinion.position
    )
    return Perspective.objects.create(
        generation=generation, lineage=lineage, position=opinion.position, member_count=3
    )


def add_derived(opinion) -> None:
    """Insert one membership and one embedding for the Opinion's current revision."""
    perspective = _perspective(opinion)
    OpinionPerspective.objects.create(
        perspective=perspective,
        generation_id=perspective.generation_id,
        opinion_id=opinion.pk,
        opinion_revision=opinion.revision,
        similarity=0.9,
    )
    OpinionEmbedding.objects.create(
        opinion_id=opinion.pk,
        opinion_revision=opinion.revision,
        model_key=MODEL_KEY,
        dimension=3,
        vector=[0.1, 0.2, 0.3],
    )


def derived_count(opinion_ids) -> int:
    return (
        OpinionPerspective.objects.filter(opinion_id__in=opinion_ids).count()
        + OpinionEmbedding.objects.filter(opinion_id__in=opinion_ids).count()
    )
