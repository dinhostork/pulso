"""Private Recommendation state (ADR-0019).

Every row belongs to one account and disappears with it. Relations have no
reverse accessor, so `accounts` and `news` cannot reach these rows. No column
holds a position value, an Opinion or Perspective reference, text, a URL or a
vector; `tests/recommendation/test_schema.py` pins the exact columns.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q

from .domain.areas import InterestArea
from .domain.preferences import PreferenceState
from .domain.profiles import STORY_KINDS, ProfileEntryKind

MAX_PROFILE_KEY_LENGTH = 128


def _enum_field(enum, **kwargs):
    return models.CharField(
        max_length=max(len(value) for value in enum),
        choices=[(value.value, value.name.replace("_", " ").title()) for value in enum],
        **kwargs,
    )


def _values(enum):
    return tuple(value.value for value in enum)


def _checked(condition, name):
    return models.CheckConstraint(condition=condition, name=f"recommendation_{name}")


def _unique(fields, name):
    return models.UniqueConstraint(fields=fields, name=f"recommendation_{name}")


def _user_key():
    """The account of a row whose unique constraint already leads with it."""

    return models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, db_index=False, related_name="+"
    )


def _user_one_to_one():
    return models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )


def _story(**kwargs):
    # Private signals never block Story cleanup. The index serves that cascade.
    return models.ForeignKey("news.Story", on_delete=models.CASCADE, related_name="+", **kwargs)


class RecommendationPreference(models.Model):
    """One account's personalization state.

    No row means active, with the notice not yet seen. `notice_version` is the
    last version the reader acknowledged. Signals older than `signals_since`,
    the time of the last reset, never count; null means there was no reset.
    """

    user = _user_one_to_one()
    state = _enum_field(PreferenceState, default=PreferenceState.ACTIVE.value)
    paused_at = models.DateTimeField(null=True, blank=True)
    notice_version = models.PositiveSmallIntegerField(null=True, blank=True)
    notice_seen_at = models.DateTimeField(null=True, blank=True)
    signals_since = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            _checked(
                Q(state=PreferenceState.ACTIVE.value, paused_at__isnull=True)
                | Q(state=PreferenceState.PAUSED.value, paused_at__isnull=False),
                "preference_paused_at_valid",
            ),
            _checked(
                Q(notice_version__isnull=True, notice_seen_at__isnull=True)
                # A null version alone would make this check unknown, and so pass.
                | Q(
                    notice_version__isnull=False,
                    notice_version__gte=1,
                    notice_seen_at__isnull=False,
                ),
                "preference_notice_valid",
            ),
        ]


class InterestSelection(models.Model):
    """One area the reader chose."""

    user = _user_key()
    area = _enum_field(InterestArea)

    class Meta:
        constraints = [
            _unique(["user", "area"], "selection_user_area_uniq"),
            _checked(Q(area__in=_values(InterestArea)), "selection_area_valid"),
        ]


class StoryDismissal(models.Model):
    """One "Not interested" choice."""

    user = _user_key()
    story = _story()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [_unique(["user", "story"], "dismissal_user_story_uniq")]


class InterestProfile(models.Model):
    """The derived interests of one account, rebuildable from its signals.

    `input_signature` identifies the signals it was built from and
    `profile_key` the builder version. A mismatch in either makes it stale.
    """

    user = _user_one_to_one()
    input_signature = models.CharField(max_length=64)
    profile_key = models.CharField(max_length=MAX_PROFILE_KEY_LENGTH)
    computed_at = models.DateTimeField()

    class Meta:
        constraints = [
            _checked(Q(input_signature__regex=r"^[0-9a-f]{64}$"), "profile_signature_valid"),
            _checked(~Q(profile_key=""), "profile_key_not_empty"),
        ]


class InterestProfileEntry(models.Model):
    """One interest: a chosen area, or a Story the reader saved, discussed or read.

    A Story entry points at the Story instead of copying its vector, so ranking
    uses the current embedding. `evidence_at` dates the signal for decay; a
    chosen area does not decay and has none.
    """

    # Both unique constraints lead with `profile`.
    profile = models.ForeignKey(
        InterestProfile, on_delete=models.CASCADE, related_name="entries", db_index=False
    )
    kind = _enum_field(ProfileEntryKind)
    area = _enum_field(InterestArea, null=True, blank=True)
    story = _story(null=True, blank=True)
    base_weight = models.FloatField()
    evidence_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            # Null areas and null Stories are distinct, so each constraint
            # applies only to the entries that have its target.
            _unique(["profile", "area"], "entry_profile_area_uniq"),
            _unique(["profile", "kind", "story"], "entry_profile_kind_story_uniq"),
            _checked(
                Q(
                    kind=ProfileEntryKind.AREA.value,
                    area__isnull=False,
                    story__isnull=True,
                    evidence_at__isnull=True,
                )
                | Q(
                    kind__in=_values(STORY_KINDS),
                    area__isnull=True,
                    story__isnull=False,
                    evidence_at__isnull=False,
                ),
                "entry_one_target",
            ),
            _checked(Q(area__isnull=True) | Q(area__in=_values(InterestArea)), "entry_area_valid"),
            # PostgreSQL orders NaN above every number, so the upper bound rejects it.
            _checked(Q(base_weight__gt=0, base_weight__lte=1), "entry_weight_valid"),
        ]
