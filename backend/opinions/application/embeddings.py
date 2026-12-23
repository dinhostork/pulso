"""The embedding provider and the generation keys configured for Opinions (#94)."""

from functools import cache

from django.conf import settings

from opinions.domain.generations import GenerationKeys
from opinions.domain.grouping import GroupingParameters, TopicCorrection
from semantic.ports import EmbeddingModel, EmbeddingProvider
from semantic.providers import embedding_provider_for

# No labeler exists until #95; its key replaces this one and rebuilds every discussion.
LABELER_KEY = "none@0"

# One instance per process, so a worker loads the local model's weights once.
_provider = cache(embedding_provider_for)


def configured_provider() -> EmbeddingProvider:
    """The provider named by OPINIONS_EMBEDDING_PROVIDER."""

    return _provider(settings.OPINIONS_EMBEDDING_PROVIDER)


def grouping_parameters() -> GroupingParameters:
    return GroupingParameters(
        correction=TopicCorrection(settings.OPINIONS_GROUPING_CORRECTION),
        max_distance=settings.OPINIONS_GROUPING_MAX_DISTANCE,
        min_members=settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS,
        partition_bound=settings.OPINIONS_PARTITION_MAX_OPINIONS,
        lineage_min_jaccard=settings.OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD,
    )


def generation_keys(identity: EmbeddingModel) -> GenerationKeys:
    return GenerationKeys(
        model_key=identity.model_key,
        clustering_key=grouping_parameters().clustering_key,
        labeler_key=LABELER_KEY,
    )
