"""What Recommendation may read from News (#132): candidates and vectors, never a reader.

Vectors are comparable only within one `model_key`. `ranking_candidates` names
the configured one; pass it to `story_vectors` for the Stories behind signals.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime

from django.utils import timezone

from news.application.embeddings import configured_provider
from news.application.story_read import factual_snapshot, feed_eligible_stories
from news.models import Story, StoryArticle, StoryEmbedding


@dataclass(frozen=True)
class RankingCandidate:
    story_id: int
    created_at: datetime
    #: The latest publication, never in the future; the creation time when unknown.
    published_at: datetime
    source_ids: tuple[int, ...]
    #: None when the Story has no vector of the configured model yet.
    vector: list[float] | None


@dataclass(frozen=True)
class RankingCandidates:
    model_key: str
    #: In Latest order.
    stories: tuple[RankingCandidate, ...]


def ranking_model_key() -> str:
    """The embedding model whose vectors rank Stories now."""

    return configured_provider().identity.model_key


def story_vectors(story_ids: Collection[int], *, model_key: str) -> dict[int, list[float]]:
    """The vectors of the ACTIVE Stories among `story_ids` that have one for `model_key`."""

    return dict(
        StoryEmbedding.objects.filter(
            story_id__in=story_ids, model_key=model_key, story__status=Story.Status.ACTIVE
        ).values_list("story_id", "vector")
    )


def _source_ids(story_ids: Collection[int]) -> dict[int, tuple[int, ...]]:
    sources: dict[int, set[int]] = {}
    for story_id, source_id in StoryArticle.objects.filter(story_id__in=story_ids).values_list(
        "story_id", "article__source_id"
    ):
        sources.setdefault(story_id, set()).add(source_id)
    return {story_id: tuple(sorted(ids)) for story_id, ids in sources.items()}


def ranking_candidates(*, limit: int) -> RankingCandidates:
    """The most recent feed-eligible Stories, read in one factual snapshot."""

    model_key, now = ranking_model_key(), timezone.now()
    with factual_snapshot():
        rows = list(
            feed_eligible_stories().values_list("pk", "created_at", "last_published_at")[:limit]
        )
        story_ids = [pk for pk, _, _ in rows]
        vectors = story_vectors(story_ids, model_key=model_key)
        sources = _source_ids(story_ids)
    return RankingCandidates(
        model_key=model_key,
        stories=tuple(
            RankingCandidate(
                story_id=pk,
                created_at=created_at,
                published_at=min(last_published_at or created_at, now),
                source_ids=sources[pk],
                vector=vectors.get(pk),
            )
            for pk, created_at, last_published_at in rows
        ),
    )
