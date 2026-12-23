"""Rebuild one Story's Perspectives as a coherent generation (#94, ADR-0016).

Snapshot, embed, group, describe, then persist under a compare-and-swap.
Embedding, grouping and labelling run outside every lock. Each write holds the
Story's DiscussionState row, the mutex of all derived writes, and re-reads
what it depends on after the lock is granted: a participation write either
committed before (and is seen) or is waiting for the row (and marks the
discussion STALE afterwards).
Account, Position, Opinion and Reply rows are never locked here.
"""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from itertools import batched
from time import monotonic

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from news.application.story_read import StoryNotFound, story_participation_state
from opinions.application.discussion_read import _discussion_snapshot
from opinions.application.discussion_state import TRIGGER_WRITE, schedule_refresh
from opinions.application.embeddings import (
    configured_labeler,
    configured_provider,
    generation_keys,
    grouping_parameters,
)
from opinions.domain.counterpoints import Candidate, Counterpoint, link_counterpoints
from opinions.domain.generations import GenerationKeys, input_signature
from opinions.domain.grouping import (
    GroupingResult,
    OpinionGroup,
    OpinionVector,
    PreviousPerspective,
    group_opinions,
)
from opinions.domain.lifecycle import ContentState, PositionValue
from opinions.domain.representatives import representative_ranks
from opinions.domain.text import MAX_DISCUSSION_TEXT
from opinions.models import (
    DiscussionGeneration,
    DiscussionState,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
    RefreshState,
    RelationKind,
)
from semantic.ports import EmbeddingError, EmbeddingProvider, Vector
from semantic.providers import UnknownEmbeddingProvider
from semantic.vectors import embed_texts

logger = logging.getLogger("pulso.opinions.engine")

TRIGGER_SUPERSEDED = "superseded"
# Stored similarities are rounded, which also keeps a float64 cosine such as
# 1.0000000000000002 inside the column's -1..1 range.
SIMILARITY_DECIMALS = 6


class RefreshOutcome(StrEnum):
    CURRENT = "current"
    NOOP = "noop"
    SUPERSEDED = "superseded"
    SKIPPED = "skipped"
    PROVIDER_FAILED = "provider_failed"
    REFRESH_FAILED = "refresh_failed"


_FAILURES = (RefreshOutcome.PROVIDER_FAILED, RefreshOutcome.REFRESH_FAILED)


@dataclass(frozen=True)
class EligibleOpinion:
    opinion_id: int
    revision: int
    position: PositionValue
    body: str
    created_at: datetime


@dataclass(frozen=True)
class DiscussionSnapshot:
    story_id: int
    keys: GenerationKeys
    signature: str
    opinions: tuple[EligibleOpinion, ...]
    embedded: frozenset[int]  # Opinions whose stored vector matches their revision
    generation_id: int | None
    previous: tuple[PreviousPerspective, ...]
    # Previous Perspectives whose every membership was purged: nothing can
    # match them, so they retire without entering the grouping.
    emptied_lineage_ids: tuple[int, ...]
    attempts: int
    covered: bool  # CURRENT, with a generation of exactly this signature


@dataclass(frozen=True)
class RefreshResult:
    """The outcome and bounded counts of one refresh; never an ID or content."""

    outcome: RefreshOutcome
    eligible_count: int = 0
    embedded_count: int = 0
    group_count: int = 0
    unassigned_count: int = 0
    unlabelled_count: int = 0
    relation_count: int = 0
    model_key: str = ""
    clustering_key: str = ""
    attempt: int = 0
    exception_class: str = ""
    error_kind: str = ""


class _Settled(Exception):
    """The committed input no longer matches the snapshot; carries the outcome."""

    def __init__(self, outcome: RefreshOutcome):
        self.outcome = outcome
        super().__init__(outcome)


# Snapshot --------------------------------------------------------------------


def _admit(story_id: int) -> bool:
    """Whether the Story takes part; gives it a state row if it has none.

    Opinions published before the write hooks (#90) have no row, and the
    refresh needs one to lock.
    """

    with transaction.atomic():
        try:
            if story_participation_state(story_id) != "AVAILABLE":
                return False
        except StoryNotFound:
            return False
        DiscussionState.objects.bulk_create(
            [DiscussionState(story_id=story_id, refresh_state=RefreshState.STALE)],
            ignore_conflicts=True,
        )
    return True


def _eligible(story_id: int):
    return Opinion.objects.filter(story_id=story_id, state=ContentState.PUBLISHED).order_by("pk")


def _current_generation(story_id: int) -> tuple[int, str] | tuple[None, None]:
    row = (
        DiscussionGeneration.objects.filter(story_id=story_id, is_current=True)
        .values_list("pk", "input_signature")
        .first()
    )
    return row or (None, None)


def _previous(generation_id: int | None) -> tuple[tuple[PreviousPerspective, ...], tuple[int, ...]]:
    if generation_id is None:
        return (), ()
    perspectives = Perspective.objects.filter(generation_id=generation_id).order_by("lineage_id")
    members: dict[int, set[int]] = {}
    for perspective_id, opinion_id in OpinionPerspective.objects.filter(
        generation_id=generation_id
    ).values_list("perspective_id", "opinion_id"):
        members.setdefault(perspective_id, set()).add(opinion_id)
    previous, emptied = [], []
    for perspective_id, lineage_id, position in perspectives.values_list(
        "pk", "lineage_id", "position"
    ):
        if perspective_id in members:
            previous.append(
                PreviousPerspective(
                    lineage_id, PositionValue(position), frozenset(members[perspective_id])
                )
            )
        else:
            emptied.append(lineage_id)
    return tuple(previous), tuple(emptied)


def snapshot_discussion(story_id: int, keys: GenerationKeys) -> DiscussionSnapshot:
    """Read the whole refresh input in one REPEATABLE READ, READ ONLY transaction."""

    with _discussion_snapshot():
        state = DiscussionState.objects.get(story_id=story_id)
        opinions = tuple(
            EligibleOpinion(pk, revision, PositionValue(position), body, created_at)
            for pk, revision, position, body, created_at in _eligible(story_id).values_list(
                "pk", "revision", "position", "body", "created_at"
            )
        )
        stored = dict(
            OpinionEmbedding.objects.filter(
                opinion__story_id=story_id, model_key=keys.model_key
            ).values_list("opinion_id", "opinion_revision")
        )
        generation_id, generation_signature = _current_generation(story_id)
        previous, emptied = _previous(generation_id)
    signature = input_signature(((o.opinion_id, o.revision, o.position) for o in opinions), keys)
    return DiscussionSnapshot(
        story_id=story_id,
        keys=keys,
        signature=signature,
        opinions=opinions,
        embedded=frozenset(
            o.opinion_id for o in opinions if stored.get(o.opinion_id) == o.revision
        ),
        generation_id=generation_id,
        previous=previous,
        emptied_lineage_ids=emptied,
        attempts=state.attempts,
        covered=state.refresh_state == RefreshState.CURRENT and generation_signature == signature,
    )


# Compare-and-swap ------------------------------------------------------------


def _vectors_missing(snapshot: DiscussionSnapshot) -> bool:
    """Whether an eligible Opinion has no stored vector for its committed revision."""

    return (
        _eligible(snapshot.story_id)
        .filter(
            ~Exists(
                OpinionEmbedding.objects.filter(
                    opinion_id=OuterRef("pk"),
                    opinion_revision=OuterRef("revision"),
                    model_key=snapshot.keys.model_key,
                )
            )
        )
        .exists()
    )


def _settled(
    state: DiscussionState, snapshot: DiscussionSnapshot, *, vectors: bool
) -> RefreshOutcome | None:
    """Under the state lock: why this refresh must not write, or None when it may.

    The generation is compared as well as the signature. Removing and
    restoring an Opinion returns to an earlier signature, and a refresh that
    ran in between has already replaced the generation this one read.

    With `vectors`, the stored vectors must still exist too. An operator's
    reprocess (#97) deletes them without changing the signature, and a
    generation built from them would hide that the discussion is due.
    """

    committed = input_signature(
        _eligible(snapshot.story_id).values_list("pk", "revision", "position"), snapshot.keys
    )
    generation_id, generation_signature = _current_generation(snapshot.story_id)
    if state.refresh_state == RefreshState.CURRENT and generation_signature == committed:
        return RefreshOutcome.NOOP  # Another run already covers the committed input.
    if committed != snapshot.signature or generation_id != snapshot.generation_id:
        return RefreshOutcome.SUPERSEDED
    if vectors and _vectors_missing(snapshot):
        return RefreshOutcome.SUPERSEDED
    return None


@contextmanager
def _locked_state(
    snapshot: DiscussionSnapshot, *, vectors: bool = False
) -> Iterator[DiscussionState]:
    """A transaction holding DiscussionState for an input that is still the snapshot's.

    Raises `_Settled` otherwise. A superseded discussion is left STALE and
    queued again; that commits before the exception leaves this block.
    """

    with transaction.atomic():
        state = DiscussionState.objects.select_for_update().get(story_id=snapshot.story_id)
        outcome = _settled(state, snapshot, vectors=vectors)
        if outcome is None:
            yield state
            return
        if outcome is RefreshOutcome.SUPERSEDED:
            if state.refresh_state != RefreshState.STALE:
                state.refresh_state = RefreshState.STALE
                state.refresh_error = ""
                state.save(update_fields=["refresh_state", "refresh_error", "updated_at"])
            schedule_refresh(snapshot.story_id, trigger=TRIGGER_SUPERSEDED)
    raise _Settled(outcome)


# Embeddings ------------------------------------------------------------------


def _store_vectors(
    snapshot: DiscussionSnapshot,
    batch: tuple[EligibleOpinion, ...],
    vectors: tuple[Vector, ...],
    dimension: int,
) -> None:
    """Persist one batch; an Opinion erased or edited meanwhile never gets its vector.

    The re-read under the lock is what keeps a vector from being recreated for
    text that was just erased.
    """

    now = timezone.now()
    with transaction.atomic():
        DiscussionState.objects.select_for_update().get(story_id=snapshot.story_id)
        revisions = dict(
            Opinion.objects.filter(
                pk__in=[opinion.opinion_id for opinion in batch], state=ContentState.PUBLISHED
            ).values_list("pk", "revision")
        )
        OpinionEmbedding.objects.bulk_create(
            [
                OpinionEmbedding(
                    opinion_id=opinion.opinion_id,
                    opinion_revision=opinion.revision,
                    model_key=snapshot.keys.model_key,
                    dimension=dimension,
                    vector=list(vector),
                    generated_at=now,
                )
                for opinion, vector in zip(batch, vectors, strict=True)
                if revisions.get(opinion.opinion_id) == opinion.revision
            ],
            update_conflicts=True,
            unique_fields=["opinion", "model_key"],
            update_fields=["opinion_revision", "dimension", "vector", "generated_at"],
        )


def _embed_missing(snapshot: DiscussionSnapshot, provider: EmbeddingProvider) -> int:
    missing = [o for o in snapshot.opinions if o.opinion_id not in snapshot.embedded]
    size = settings.OPINIONS_EMBEDDING_MAX_BATCH
    for batch in batched(missing, size, strict=False):
        vectors = embed_texts(
            provider,
            [opinion.body for opinion in batch],
            max_chars=MAX_DISCUSSION_TEXT,
            max_batch=size,
        )
        _store_vectors(snapshot, batch, vectors, provider.identity.dimension)
    return len(missing)


def _stored_vectors(snapshot: DiscussionSnapshot) -> Mapping[int, Vector]:
    """Vectors as stored, so a rebuild groups exactly what the first build grouped."""

    rows = OpinionEmbedding.objects.filter(
        opinion__story_id=snapshot.story_id, model_key=snapshot.keys.model_key
    ).values_list("opinion_id", "opinion_revision", "vector")
    stored = {
        (opinion_id, revision): tuple(float(value) for value in vector)
        for opinion_id, revision, vector in rows
    }
    vectors = {
        opinion.opinion_id: stored[opinion.opinion_id, opinion.revision]
        for opinion in snapshot.opinions
        if (opinion.opinion_id, opinion.revision) in stored
    }
    if len(vectors) != len(snapshot.opinions):
        # Only a write, a purge or a reprocess removes a vector: let the lock decide.
        with _locked_state(snapshot, vectors=True):
            raise RuntimeError("An eligible Opinion has no stored vector.")
    return vectors


# Generation ------------------------------------------------------------------


def _group(snapshot: DiscussionSnapshot, vectors: Mapping[int, Vector]) -> GroupingResult:
    return group_opinions(
        (
            OpinionVector(o.opinion_id, o.position, vectors[o.opinion_id], o.created_at)
            for o in snapshot.opinions
        ),
        snapshot.previous,
        grouping_parameters(),
    )


@dataclass(frozen=True)
class PerspectiveContent:
    """Everything one new Perspective row and its memberships hold."""

    group: OpinionGroup
    label_terms: tuple[str, ...]
    similarities: Mapping[int, float]  # as stored
    ranks: Mapping[int, int]  # representatives only


@dataclass(frozen=True)
class GenerationContent:
    perspectives: tuple[PerspectiveContent, ...]
    counterpoints: tuple[Counterpoint, ...]  # by index in `perspectives`
    retired_lineage_ids: tuple[int, ...]


def _describe(snapshot: DiscussionSnapshot, grouping: GroupingResult) -> GenerationContent:
    """Label each group, choose its representatives and link counterpoints."""

    labels = configured_labeler().label(
        [group.member_ids for group in grouping.groups],
        {opinion.opinion_id: opinion.body for opinion in snapshot.opinions},
    )
    perspectives = []
    for group, terms in zip(grouping.groups, labels, strict=True):
        # Ranked as stored, so the ranks agree with any list read by similarity.
        similarities = {
            member.opinion_id: round(member.similarity, SIMILARITY_DECIMALS)
            for member in group.members
        }
        perspectives.append(
            PerspectiveContent(group, terms, similarities, representative_ranks(similarities))
        )
    counterpoints = link_counterpoints(
        [Candidate(group.position, group.centroid, group.lineage_id) for group in grouping.groups],
        settings.OPINIONS_COUNTERPOINT_MIN_SIMILARITY,
    )
    return GenerationContent(tuple(perspectives), counterpoints, grouping.retired_lineage_ids)


def _insert_generation(
    snapshot: DiscussionSnapshot, content: GenerationContent, now: datetime
) -> None:
    """Insert the generation as current.

    Bulk inserts bypass the models' `clean()` guards. The rows hold them by
    construction: a kept lineage comes from the same Story and position, and
    every row below takes its position and generation from the same group.
    """

    story_id = snapshot.story_id
    DiscussionGeneration.objects.filter(story_id=story_id, is_current=True).update(is_current=False)
    generation = DiscussionGeneration.objects.create(
        story_id=story_id,
        input_signature=snapshot.signature,
        model_key=snapshot.keys.model_key,
        clustering_key=snapshot.keys.clustering_key,
        labeler_key=snapshot.keys.labeler_key,
        is_current=True,
        generated_at=now,
    )
    groups = [perspective.group for perspective in content.perspectives]
    created = iter(
        PerspectiveLineage.objects.bulk_create(
            PerspectiveLineage(story_id=story_id, position=group.position, created_at=now)
            for group in groups
            if group.lineage_id is None
        )
    )
    rows = Perspective.objects.bulk_create(
        Perspective(
            generation=generation,
            lineage_id=next(created).pk if group.lineage_id is None else group.lineage_id,
            position=group.position,
            label_terms=list(perspective.label_terms),
            member_count=len(group.members),
        )
        for perspective, group in zip(content.perspectives, groups, strict=True)
    )
    revisions = {opinion.opinion_id: opinion.revision for opinion in snapshot.opinions}
    OpinionPerspective.objects.bulk_create(
        OpinionPerspective(
            perspective=row,
            generation=generation,
            opinion_id=opinion_id,
            opinion_revision=revisions[opinion_id],
            similarity=similarity,
            representative_rank=perspective.ranks.get(opinion_id),
        )
        for row, perspective in zip(rows, content.perspectives, strict=True)
        for opinion_id, similarity in perspective.similarities.items()
    )
    PerspectiveRelation.objects.bulk_create(
        PerspectiveRelation(
            generation=generation,
            source=rows[link.source],
            target=rows[link.target],
            kind=RelationKind.COUNTERPOINT,
            similarity=round(link.similarity, SIMILARITY_DECIMALS),
        )
        for link in content.counterpoints
    )
    PerspectiveLineage.objects.filter(
        pk__in=(*content.retired_lineage_ids, *snapshot.emptied_lineage_ids)
    ).update(retired_at=now)


def _prune_generations(story_id: int) -> None:
    """Delete generations beyond the retained ones, and the labels of those kept.

    A superseded label may hold words of an Opinion that has since been
    erased, and nothing reads it.
    """

    superseded = DiscussionGeneration.objects.filter(story_id=story_id, is_current=False)
    expired = list(
        superseded.order_by("-pk").values_list("pk", flat=True)[
            settings.OPINIONS_GENERATIONS_RETAINED :
        ]
    )
    if expired:
        DiscussionGeneration.objects.filter(pk__in=expired).delete()
    Perspective.objects.filter(generation__story_id=story_id, generation__is_current=False).exclude(
        label_terms=[]
    ).update(label_terms=[])


def _persist(snapshot: DiscussionSnapshot, content: GenerationContent) -> None:
    now = timezone.now()
    with _locked_state(snapshot, vectors=True) as state:
        _insert_generation(snapshot, content, now)
        _prune_generations(snapshot.story_id)
        state.refresh_state = RefreshState.CURRENT
        state.input_signature = snapshot.signature
        state.refresh_error = ""
        state.attempts = 0
        state.refreshed_at = now
        state.save()


# Refresh ---------------------------------------------------------------------


def _record_failure(
    story_id: int, snapshot: DiscussionSnapshot | None, outcome: RefreshOutcome
) -> RefreshOutcome:
    """Mark FAILED, unless a newer write or run has already decided the state."""

    if snapshot is None:
        with transaction.atomic():
            state = DiscussionState.objects.select_for_update().get(story_id=story_id)
            if state.refresh_state != RefreshState.CURRENT:
                _fail(state, outcome)
        return outcome
    try:
        with _locked_state(snapshot) as state:
            _fail(state, outcome)
    except _Settled as settled:
        return settled.outcome
    return outcome


def _fail(state: DiscussionState, outcome: RefreshOutcome) -> None:
    state.refresh_state = RefreshState.FAILED
    state.refresh_error = str(outcome)
    state.attempts += 1
    state.save(update_fields=["refresh_state", "refresh_error", "attempts", "updated_at"])


def _refresh(story_id: int, provider: EmbeddingProvider | None) -> RefreshResult:
    if not _admit(story_id):
        return RefreshResult(RefreshOutcome.SKIPPED)
    snapshot = None
    result = RefreshResult(RefreshOutcome.CURRENT)
    try:
        provider = provider or configured_provider()
        keys = generation_keys(provider.identity)
        result = replace(result, model_key=keys.model_key, clustering_key=keys.clustering_key)
        snapshot = snapshot_discussion(story_id, keys)
        result = replace(
            result, eligible_count=len(snapshot.opinions), attempt=snapshot.attempts + 1
        )
        if snapshot.covered:
            return replace(result, outcome=RefreshOutcome.NOOP)
        result = replace(result, embedded_count=_embed_missing(snapshot, provider))
        grouping = _group(snapshot, _stored_vectors(snapshot))
        content = _describe(snapshot, grouping)
        result = replace(
            result,
            group_count=len(grouping.groups),
            unassigned_count=sum(partition.unassigned for partition in grouping.partitions),
            unlabelled_count=sum(not p.label_terms for p in content.perspectives),
            relation_count=len(content.counterpoints),
        )
        _persist(snapshot, content)
        return result
    except _Settled as settled:
        return replace(result, outcome=settled.outcome)
    except (EmbeddingError, UnknownEmbeddingProvider) as error:
        failure, caught = RefreshOutcome.PROVIDER_FAILED, error
    except Exception as error:
        failure, caught = RefreshOutcome.REFRESH_FAILED, error
    return replace(
        result,
        outcome=_record_failure(story_id, snapshot, failure),
        exception_class=type(caught).__name__,
        error_kind=str(getattr(caught, "kind", "")),
    )


def refresh_discussion(
    story_id: int, *, trigger: str = TRIGGER_WRITE, provider: EmbeddingProvider | None = None
) -> RefreshResult:
    """Bring one Story's Perspectives up to date; safe to repeat and to run concurrently.

    Must be called outside a transaction. Every failure is recorded on
    DiscussionState and returned; the previous generation stays current.
    """

    started = monotonic()
    result = _refresh(story_id, provider)
    extra = {
        "operation": "discussion_refresh",
        "outcome": str(result.outcome),
        "duration_ms": round((monotonic() - started) * 1000),
        "trigger": trigger,
    }
    if result.outcome is not RefreshOutcome.SKIPPED:
        extra |= {
            "eligible_count": result.eligible_count,
            "embedded_count": result.embedded_count,
            "group_count": result.group_count,
            "unassigned_count": result.unassigned_count,
            "unlabelled_count": result.unlabelled_count,
            "relation_count": result.relation_count,
            "model_key": result.model_key,
            "clustering_key": result.clustering_key,
            "attempt": result.attempt,
        }
    if result.exception_class:
        extra |= {"exception_class": result.exception_class, "error_kind": result.error_kind}
    level = logging.WARNING if result.outcome in _FAILURES else logging.INFO
    logger.log(level, "discussion_refresh", extra=extra)
    return result
