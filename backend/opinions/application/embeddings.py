"""The embedding provider, labeler and generation keys configured for Opinions (#94, #95)."""

from functools import cache

from django.conf import settings

from opinions.domain.counterpoints import counterpoint_key
from opinions.domain.generations import GenerationKeys
from opinions.domain.grouping import GroupingParameters, TopicCorrection
from opinions.domain.labels import KeyTermLabeler, PerspectiveLabeler
from semantic.ports import EmbeddingModel, EmbeddingProvider
from semantic.providers import embedding_provider_for

# Another labeler here has another key, which rebuilds every discussion.
LABELER: PerspectiveLabeler = KeyTermLabeler()

# One instance per process, so a worker loads the local model's weights once.
_provider = cache(embedding_provider_for)


def configured_provider() -> EmbeddingProvider:
    """The provider named by OPINIONS_EMBEDDING_PROVIDER."""

    return _provider(settings.OPINIONS_EMBEDDING_PROVIDER)


def configured_labeler() -> PerspectiveLabeler:
    return LABELER


def grouping_parameters() -> GroupingParameters:
    return GroupingParameters(
        correction=TopicCorrection(settings.OPINIONS_GROUPING_CORRECTION),
        max_distance=settings.OPINIONS_GROUPING_MAX_DISTANCE,
        min_members=settings.OPINIONS_PERSPECTIVE_MIN_MEMBERS,
        partition_bound=settings.OPINIONS_PARTITION_MAX_OPINIONS,
        lineage_min_jaccard=settings.OPINIONS_PERSPECTIVE_LINEAGE_MIN_JACCARD,
    )


def generation_keys(identity: EmbeddingModel) -> GenerationKeys:
    grouping = grouping_parameters().clustering_key
    counterpoints = counterpoint_key(settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY)
    return GenerationKeys(
        model_key=identity.model_key,
        clustering_key=f"{grouping};{counterpoints}",
        labeler_key=configured_labeler().key,
    )
