"""The stored interest profile: checked at every read, rebuilt by a sweep (#138).

A profile is derived. `input_signature` identifies the exact signals behind it,
so a removed bookmark, a withdrawn Position or an expired event makes it stale
at once. A stale profile is never used: the request builds one in memory and
writes nothing, and the sweep stores it later.
"""

import hashlib
import json
import logging
import time
from collections import Counter
from collections.abc import Collection
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F, OuterRef, Q, Subquery
from django.utils import timezone

from opinions.application.ranking_signals import participated_story_ids, participation_digest
from reading.application.ranking_signals import (
    reading_evidence,
    reading_evidence_digest,
    saved_stories,
    saved_stories_digest,
)
from recommendation.application.dismissals import dismissal_cutoff
from recommendation.application.preferences import (
    PersonalizationRefused,
    chosen_areas,
    lock_active_preference,
    require_active,
)
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.domain.profile_builder import (
    AREA_WEIGHT,
    MAX_STORY_SIGNALS,
    ProfileEntries,
    StoryEntry,
    build_entries,
    profile_key,
)
from recommendation.domain.profiles import ProfileEntryKind
from recommendation.domain.signals import STRONG_WEIGHT, reading_weight
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    RecommendationPreference,
    StoryDismissal,
)

logger = logging.getLogger("pulso.recommendation.profiles")

#: Reads over 30 seconds, as Reading reports them.
LONG_READS = frozenset({"FROM_30_TO_120S", "OVER_120S"})
#: More than a profile keeps, because an older long read outranks a recent open.
MAX_READ_STORIES = 1000
PRUNE_BATCH_SIZE = 1000
PRUNE_MAX_BATCHES = 100


@dataclass(frozen=True)
class Profile:
    entries: ProfileEntries
    #: False when the stored profile was missing or stale. Safe to log.
    stored: bool


class RebuildOutcome(StrEnum):
    #: New entries were stored.
    REBUILT = "rebuilt"
    #: The stored entries were already right; only `computed_at` moved.
    UNCHANGED = "unchanged"
    #: The signals changed meanwhile, so nothing was stored. The next sweep tries again.
    SUPERSEDED = "superseded"
    #: The account is paused, or has not seen the current notice.
    INACTIVE = "inactive"


@dataclass(frozen=True)
class RebuildResult:
    outcomes: Counter
    failed: int
    #: Active accounts whose profile is still missing or older than a day.
    overdue: int


def current_profile_key() -> str:
    return profile_key(
        signal_days=settings.RECOMMENDATION_SIGNAL_WINDOW_DAYS,
        reading_days=settings.READING_EVENT_RETENTION_DAYS,
    )


@dataclass(frozen=True)
class _Windows:
    """From when the signals of one account count."""

    strong: datetime
    reading: datetime

    @classmethod
    def of(cls, preference: RecommendationPreference, now: datetime) -> "_Windows":
        def since(days: int) -> datetime:
            start = now - timedelta(days=days)
            return max(start, preference.signals_since or start)

        return cls(
            strong=since(settings.RECOMMENDATION_SIGNAL_WINDOW_DAYS),
            reading=since(settings.READING_EVENT_RETENTION_DAYS),
        )


def _areas(user_id: int) -> frozenset[InterestArea]:
    return frozenset(InterestArea(area) for area in chosen_areas(user_id))


def input_signature(
    preference: RecommendationPreference, areas: Collection[InterestArea], now: datetime
) -> str:
    """Identifies the signals that count now. Three indexed statements, whatever their number."""

    user_id, windows = preference.user_id, _Windows.of(preference, now)
    content = [
        None if preference.signals_since is None else preference.signals_since.isoformat(),
        sorted(areas),
        saved_stories_digest(user_id=user_id, since=windows.strong),
        reading_evidence_digest(user_id=user_id, since=windows.reading),
        participation_digest(user_id=user_id, since=windows.strong),
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


def _entries_from_signals(
    preference: RecommendationPreference, areas: Collection[InterestArea], now: datetime
) -> ProfileEntries:
    user_id, windows = preference.user_id, _Windows.of(preference, now)
    saved = saved_stories(user_id=user_id, since=windows.strong, limit=MAX_STORY_SIGNALS)
    joined = participated_story_ids(user_id=user_id, since=windows.strong, limit=MAX_STORY_SIGNALS)
    read = reading_evidence(user_id=user_id, since=windows.reading, limit=MAX_READ_STORIES)
    kinds = ProfileEntryKind
    return build_entries(
        areas,
        [
            *(StoryEntry(kinds.SAVED, s.story_id, STRONG_WEIGHT, s.saved_at) for s in saved),
            *(
                StoryEntry(kinds.DISCUSSED, j.story_id, STRONG_WEIGHT, j.declared_at)
                for j in joined
            ),
            *(
                StoryEntry(
                    kinds.READ,
                    item.story_id,
                    reading_weight(
                        long_read=item.longest_read in LONG_READS,
                        source_opened=item.source_opened,
                    ),
                    item.latest_at,
                )
                for item in read
            ),
        ],
    )


def _stored_entries(profile: InterestProfile) -> ProfileEntries:
    rows = InterestProfileEntry.objects.filter(profile=profile).values_list(
        "kind", "area", "story_id", "base_weight", "evidence_at"
    )
    areas, stories = set(), []
    for kind, area, story_id, weight, evidence_at in rows:
        if kind == ProfileEntryKind.AREA:
            areas.add(InterestArea(area))
        else:
            stories.append(StoryEntry(ProfileEntryKind(kind), story_id, weight, evidence_at))
    return build_entries(areas, stories)


def load_profile(preference: RecommendationPreference) -> Profile:
    """The profile of an active account for one request. Never writes.

    Raises `PersonalizationRefused` for a paused account, or one that has not
    seen the current notice, before reading any signal.
    """

    require_active(preference)
    now, areas = timezone.now(), _areas(preference.user_id)
    signature = input_signature(preference, areas, now)
    profile = InterestProfile.objects.filter(user_id=preference.user_id).first()
    if (
        profile is not None
        and profile.input_signature == signature
        and profile.profile_key == current_profile_key()
    ):
        return Profile(_stored_entries(profile), stored=True)
    return Profile(_entries_from_signals(preference, areas, now), stored=False)


@contextmanager
def _signal_snapshot():
    """Every read inside sees the same rows.

    Read apart, a bookmark made and removed between two statements could leave
    entries that belong to no signature.
    """

    if connection.in_atomic_block:
        raise RuntimeError("A profile rebuild cannot run inside another transaction")
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        yield


def _before_storing() -> None:
    """Deterministic concurrency-test seam; intentionally does nothing."""


def rebuild_profile(user_id: int) -> RebuildOutcome:
    """Build one account's profile from its signals and store it.

    The signals are read without a lock. The preference lock is taken only to
    store, after checking that nothing changed, so a reset or a pause that
    committed meanwhile wins and deleted data cannot come back.
    """

    now = timezone.now()
    with _signal_snapshot():
        preference = RecommendationPreference.objects.filter(user_id=user_id).first()
        try:
            require_active(preference)
        except PersonalizationRefused:
            return RebuildOutcome.INACTIVE
        areas = _areas(user_id)
        signature = input_signature(preference, areas, now)
        entries = _entries_from_signals(preference, areas, now)
    _before_storing()
    with transaction.atomic():
        try:
            locked = lock_active_preference(user_id)
        except PersonalizationRefused:
            return RebuildOutcome.INACTIVE
        # The signature covers `signals_since`, so a reset always changes it.
        if input_signature(locked, _areas(user_id), now) != signature:
            return RebuildOutcome.SUPERSEDED
        return _store(user_id, signature, entries, now)


def _store(user_id: int, signature: str, entries: ProfileEntries, now: datetime) -> RebuildOutcome:
    key = current_profile_key()
    profile = InterestProfile.objects.select_for_update().filter(user_id=user_id).first()
    unchanged = (
        profile is not None
        and (profile.input_signature, profile.profile_key) == (signature, key)
        and _stored_entries(profile) == entries
    )
    if profile is None:
        profile = InterestProfile(user_id=user_id)
    profile.input_signature, profile.profile_key, profile.computed_at = signature, key, now
    profile.save()
    if unchanged:
        return RebuildOutcome.UNCHANGED
    InterestProfileEntry.objects.filter(profile=profile).delete()
    InterestProfileEntry.objects.bulk_create(
        [
            *(
                InterestProfileEntry(
                    profile=profile,
                    kind=ProfileEntryKind.AREA.value,
                    area=area.value,
                    base_weight=AREA_WEIGHT,
                )
                for area in entries.areas
            ),
            *(
                InterestProfileEntry(
                    profile=profile,
                    kind=item.kind.value,
                    story_id=item.story_id,
                    base_weight=item.base_weight,
                    evidence_at=item.evidence_at,
                )
                for item in entries.stories
            ),
        ]
    )
    return RebuildOutcome.REBUILT


def _active_accounts():
    """Active preferences with the time their profile was last built, or null."""

    return RecommendationPreference.objects.filter(
        state=PreferenceState.ACTIVE.value,
        notice_version=settings.RECOMMENDATION_NOTICE_VERSION,
    ).annotate(
        built_at=Subquery(
            InterestProfile.objects.filter(user_id=OuterRef("user_id")).values("computed_at")[:1]
        )
    )


def rebuild_profiles(*, limit: int, seconds: float) -> RebuildResult:
    """Rebuild the profiles built longest ago, until `limit` or the time budget.

    Each account has its own transactions and a failure stops only that account.
    Taking the oldest first reaches every account before any is repeated.
    """

    started = time.monotonic()
    accounts = _active_accounts().order_by(F("built_at").asc(nulls_first=True), "user_id")
    outcomes: Counter = Counter()
    failed = 0
    for user_id in list(accounts.values_list("user_id", flat=True)[:limit]):
        if time.monotonic() - started >= seconds:
            break
        try:
            outcomes[rebuild_profile(user_id)] += 1
        except Exception as error:
            # The type only: a database error message can carry IDs.
            failed += 1
            logger.error(
                "Interest profile rebuild failed",
                extra={
                    "operation": "interest_profile_rebuild",
                    "outcome": "failed",
                    "exception_class": type(error).__name__,
                },
            )
    day_ago = timezone.now() - timedelta(days=1)
    overdue = _active_accounts().filter(Q(built_at=None) | Q(built_at__lt=day_ago)).count()
    logger.info(
        "Interest profile sweep completed",
        extra={
            "operation": "interest_profile_sweep",
            "outcome": "ok" if not failed else "partial",
            **{f"{outcome.value}_count": outcomes[outcome] for outcome in RebuildOutcome},
            "failed_count": failed,
            "overdue_count": overdue,
            "duration_ms": round((time.monotonic() - started) * 1000),
        },
    )
    return RebuildResult(outcomes, failed, overdue)


def _prune(rows) -> int:
    """Delete `rows` in short transactions; what one run leaves, the next deletes."""

    deleted = 0
    for _ in range(PRUNE_MAX_BATCHES):
        with transaction.atomic():
            # Rows a control or a rebuild is changing now are left for the next run.
            ids = list(
                rows.select_for_update(of=("self",), skip_locked=True)
                .order_by("pk")
                .values_list("pk", flat=True)[:PRUNE_BATCH_SIZE]
            )
            rows.model.objects.filter(pk__in=ids).delete()
        deleted += len(ids)
        if len(ids) < PRUNE_BATCH_SIZE:
            break
    return deleted


def prune_expired() -> dict[str, int]:
    """Delete profiles nobody may use any more and dismissals that no longer count.

    A paused profile goes after its retention. So does one that nothing rebuilt
    for that long, such as when the reader never saw a new notice: its reading
    evidence has expired.
    """

    started = time.monotonic()
    cutoff = timezone.now() - timedelta(days=settings.RECOMMENDATION_PROFILE_RETENTION_DAYS)
    paused = RecommendationPreference.objects.filter(
        state=PreferenceState.PAUSED.value, paused_at__lt=cutoff
    ).values("user_id")
    counts = {
        "profiles": _prune(
            InterestProfile.objects.filter(Q(computed_at__lt=cutoff) | Q(user_id__in=paused))
        ),
        "dismissals": _prune(StoryDismissal.objects.filter(created_at__lt=dismissal_cutoff())),
    }
    logger.info(
        "Recommendation retention completed",
        extra={
            "operation": "recommendation_prune",
            "outcome": "ok",
            **{f"{name}_deleted": count for name, count in counts.items()},
            "duration_ms": round((time.monotonic() - started) * 1000),
        },
    )
    return counts
