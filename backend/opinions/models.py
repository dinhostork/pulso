"""Opinion Core and Opinion Engine persistence; cross-row transitions belong to services."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Func
from django.db.models.functions import Length
from django.db.models.lookups import Exact, GreaterThanOrEqual, LessThanOrEqual
from django.utils import timezone
from pgvector.django import VectorField

from semantic.ports import MAX_EMBEDDING_DIMENSION, MAX_MODEL_KEY_LENGTH

from .domain.labels import MAX_LABEL_TERMS
from .domain.lifecycle import ContentState, PositionEventKind, PositionState, PositionValue
from .domain.representatives import MAX_REPRESENTATIVES
from .domain.text import MAX_DISCUSSION_TEXT


class ReportReason(models.TextChoices):
    SPAM = "SPAM"
    HARASSMENT = "HARASSMENT"
    HATE = "HATE"
    VIOLENCE = "VIOLENCE"
    SEXUAL_CONTENT = "SEXUAL_CONTENT"
    PRIVATE_INFORMATION = "PRIVATE_INFORMATION"
    OTHER = "OTHER"


class ReportState(models.TextChoices):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class ReportResolution(models.TextChoices):
    ACTIONED = "ACTIONED"
    DISMISSED = "DISMISSED"
    CONTENT_DELETED = "CONTENT_DELETED"


class ModerationActionKind(models.TextChoices):
    REMOVE = "REMOVE"
    RESTORE = "RESTORE"
    DISMISS_REPORTS = "DISMISS_REPORTS"
    RESET_DISPLAY_NAME = "RESET_DISPLAY_NAME"


def _choice(field, choices, name, *, nullable=False):
    condition = models.Q(**{f"{field}__in": tuple(str(value) for value in choices)})
    if nullable:
        condition |= models.Q(**{f"{field}__isnull": True})
    return models.CheckConstraint(condition=condition, name=f"opinions_{name}")


def _checked(condition, name):
    return models.CheckConstraint(condition=condition, name=f"opinions_{name}")


def _unique(fields, name, *, condition=None):
    return models.UniqueConstraint(fields=fields, name=f"opinions_{name}", condition=condition)


def _enum_field(enum, **kwargs):
    return models.CharField(
        max_length=max(len(value) for value in enum),
        choices=[(value.value, value.name.replace("_", " ").title()) for value in enum],
        **kwargs,
    )


def _user(on_delete, *, nullable=False):
    return models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=on_delete,
        null=nullable,
        blank=nullable,
        db_index=False,
        related_name="+",
    )


def _exactly_one(*fields):
    condition = models.Q()
    for chosen in fields:
        condition |= models.Q(**{f"{field}__isnull": field != chosen for field in fields})
    return condition


class Position(models.Model):
    user = _user(models.CASCADE)
    story = models.ForeignKey("news.Story", on_delete=models.PROTECT, db_index=False)
    value = _enum_field(PositionValue)
    state = _enum_field(PositionState)
    declared_at = models.DateTimeField()
    changed_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            _unique(["user", "story"], "position_user_story_uniq"),
            _choice("value", PositionValue, "position_value_valid"),
            _choice("state", PositionState, "position_state_valid"),
        ]
        # The live Pulse groups a Story's ACTIVE Positions by value (#87).
        indexes = [
            models.Index(fields=["story", "state", "value"], name="opinions_position_pulse_idx")
        ]


class PositionEvent(models.Model):
    position = models.ForeignKey(Position, on_delete=models.CASCADE, db_index=False)
    kind = _enum_field(PositionEventKind)
    from_value = _enum_field(PositionValue, null=True, blank=True)
    to_value = _enum_field(PositionValue, null=True, blank=True)
    occurred_at = models.DateTimeField()

    class Meta:
        constraints = [
            _choice("kind", PositionEventKind, "position_event_kind_valid"),
            _choice("from_value", PositionValue, "position_event_from_valid", nullable=True),
            _choice("to_value", PositionValue, "position_event_to_valid", nullable=True),
        ]


_PUBLISHED = models.Q(state=ContentState.PUBLISHED.value)
_DELETED = models.Q(state=ContentState.DELETED.value)


def _content_constraints(model, *, has_position=False):
    live = GreaterThanOrEqual(Length("body"), 1) & LessThanOrEqual(
        Length("body"), MAX_DISCUSSION_TEXT
    )
    purged = models.Q(body="")
    if has_position:
        live = models.Q(position__isnull=False) & live
        purged &= models.Q(position__isnull=True)
    return [
        _choice("state", ContentState, f"{model}_state_valid"),
        _checked(models.Q(revision__gte=1), f"{model}_revision_positive"),
        _checked(_DELETED | live, f"{model}_live_content"),
        _checked(~_DELETED | purged, f"{model}_purged_content"),
        _checked(models.Q(author__isnull=False) | _DELETED, f"{model}_live_author"),
        _unique(["author", "client_request_id"], f"{model}_author_request_uniq"),
    ]


class Opinion(models.Model):
    story = models.ForeignKey("news.Story", on_delete=models.PROTECT, db_index=False)
    author = _user(models.SET_NULL, nullable=True)
    position = _enum_field(PositionValue, null=True, blank=True)
    body = models.TextField(blank=True)
    state = _enum_field(ContentState)
    revision = models.IntegerField(default=1)
    client_request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    state_changed_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            *_content_constraints("opinion", has_position=True),
            _choice("position", PositionValue, "opinion_position_valid", nullable=True),
            _unique(
                ["author", "story"],
                "opinion_live_author_story_uniq",
                condition=models.Q(
                    state__in=[ContentState.PUBLISHED.value, ContentState.REMOVED.value]
                ),
            ),
        ]
        indexes = [
            models.Index(fields=["story", "-created_at", "-id"], name="opinions_story_time_idx"),
            models.Index(
                fields=["story", "position", "-created_at", "-id"],
                condition=_PUBLISHED,
                name="opinions_story_pos_time_idx",
            ),
        ]


class Reply(models.Model):
    opinion = models.ForeignKey(Opinion, on_delete=models.PROTECT, db_index=False)
    author = _user(models.SET_NULL, nullable=True)
    body = models.TextField(blank=True)
    state = _enum_field(ContentState)
    revision = models.IntegerField(default=1)
    client_request_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    state_changed_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = _content_constraints("reply")
        indexes = [
            models.Index(
                fields=["opinion", "created_at", "id"],
                condition=_PUBLISHED,
                name="opinions_reply_published_idx",
            )
        ]


class Representation(models.Model):
    opinion = models.ForeignKey(Opinion, on_delete=models.CASCADE, db_index=False)
    user = _user(models.CASCADE)
    opinion_revision = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            _checked(models.Q(opinion_revision__gte=1), "representation_revision_positive"),
            _unique(["opinion", "user"], "representation_opinion_user_uniq"),
        ]


class ContentReport(models.Model):
    reporter = _user(models.SET_NULL, nullable=True)
    opinion = models.ForeignKey(
        Opinion, on_delete=models.PROTECT, null=True, blank=True, db_index=False
    )
    reply = models.ForeignKey(
        Reply, on_delete=models.PROTECT, null=True, blank=True, db_index=False
    )
    reason = _enum_field(ReportReason)
    state = _enum_field(ReportState)
    resolution = _enum_field(ReportResolution, null=True, blank=True)
    target_revision = models.IntegerField()
    body_snapshot = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            _checked(_exactly_one("opinion", "reply"), "report_one_target"),
            _choice("reason", ReportReason, "report_reason_valid"),
            _choice("state", ReportState, "report_state_valid"),
            _choice("resolution", ReportResolution, "report_resolution_valid", nullable=True),
            _checked(
                models.Q(state=ReportState.OPEN.value, resolution__isnull=True)
                | (~models.Q(state=ReportState.OPEN.value) & models.Q(resolution__isnull=False)),
                "report_resolution_state",
            ),
            _checked(models.Q(target_revision__gte=1), "report_revision_positive"),
            _checked(
                LessThanOrEqual(Length("body_snapshot"), MAX_DISCUSSION_TEXT),
                "report_snapshot_length",
            ),
            _checked(
                models.Q(state=ReportState.OPEN.value) | models.Q(body_snapshot=""),
                "report_snapshot_open_only",
            ),
            _unique(
                ["reporter", "opinion"],
                "report_reporter_opinion_uniq",
                condition=models.Q(opinion__isnull=False),
            ),
            _unique(
                ["reporter", "reply"],
                "report_reporter_reply_uniq",
                condition=models.Q(reply__isnull=False),
            ),
        ]
        indexes = [models.Index(fields=["state", "created_at"], name="opinions_report_state_idx")]


class ModerationAction(models.Model):
    opinion = models.ForeignKey(
        Opinion, on_delete=models.PROTECT, null=True, blank=True, db_index=False
    )
    reply = models.ForeignKey(
        Reply, on_delete=models.PROTECT, null=True, blank=True, db_index=False
    )
    target_user = _user(models.CASCADE, nullable=True)
    action = _enum_field(ModerationActionKind)
    reason = models.CharField(max_length=255, blank=True)
    note = models.TextField(blank=True)
    actor = _user(models.SET_NULL, nullable=True)
    actor_label = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            _checked(_exactly_one("opinion", "reply", "target_user"), "moderation_one_target"),
            _choice("action", ModerationActionKind, "moderation_action_valid"),
            _checked(
                LessThanOrEqual(Length("note"), MAX_DISCUSSION_TEXT), "moderation_note_length"
            ),
            _checked(
                models.Q(actor_label__regex=r"[^[:space:]]"), "moderation_actor_label_nonblank"
            ),
        ]


# --- Opinion Engine (#88) ----------------------------------------------------
# Derived, rebuildable rows (ADR-0016). Stories are archived, never deleted, so
# every Story reference is protected. Foreign keys carry no index of their own:
# each is the leading column of a listed unique constraint or index, or is
# never searched by (docs/architecture/opinion-engine.md "Database").


class RefreshState(models.TextChoices):
    STALE = "STALE"
    CURRENT = "CURRENT"
    FAILED = "FAILED"


class RelationKind(models.TextChoices):
    COUNTERPOINT = "COUNTERPOINT"


_SIGNATURE = r"^[0-9a-f]{64}$"
MAX_REFRESH_ERROR_LENGTH = 512


def _nonempty(field, name):
    return _checked(~models.Q(**{field: ""}), name)


def _similarity(name):
    # NaN compares greater than every number in PostgreSQL, so it fails too.
    return _checked(models.Q(similarity__gte=-1.0, similarity__lte=1.0), name)


def _story(**kwargs):
    return models.ForeignKey("news.Story", on_delete=models.PROTECT, db_index=False, **kwargs)


def _json_array_of_at_most(field, size):
    # CASE keeps jsonb_array_length from ever seeing a non-array.
    return models.Case(
        models.When(
            Exact(
                Func(F(field), function="jsonb_typeof", output_field=models.TextField()), "array"
            ),
            then=LessThanOrEqual(
                Func(F(field), function="jsonb_array_length", output_field=models.IntegerField()),
                size,
            ),
        ),
        default=models.Value(False),
        output_field=models.BooleanField(),
    )


class OpinionEmbedding(models.Model):
    """Derived vector of one Opinion revision under one embedding model."""

    opinion = models.ForeignKey(Opinion, on_delete=models.CASCADE, db_index=False)
    opinion_revision = models.IntegerField()
    model_key = models.CharField(max_length=MAX_MODEL_KEY_LENGTH)
    dimension = models.IntegerField()
    vector = VectorField()
    generated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            _checked(models.Q(opinion_revision__gte=1), "embedding_revision_positive"),
            _nonempty("model_key", "embedding_model_key_nonempty"),
            _checked(
                models.Q(dimension__gte=1, dimension__lte=MAX_EMBEDDING_DIMENSION),
                "embedding_dimension_range",
            ),
            # The column is dimension-agnostic because models differ; this keeps
            # each row's vector exactly as long as its recorded dimension.
            _checked(
                models.Q(
                    dimension=Func(
                        F("vector"), function="vector_dims", output_field=models.IntegerField()
                    )
                ),
                "embedding_vector_matches_dimension",
            ),
            _unique(["opinion", "model_key"], "embedding_opinion_model_uniq"),
        ]


class DiscussionState(models.Model):
    """Refresh state of one Story's discussion; the row is the derived-write mutex."""

    story = models.OneToOneField(
        "news.Story", on_delete=models.PROTECT, primary_key=True, related_name="+"
    )
    refresh_state = _enum_field(RefreshState)
    input_signature = models.CharField(max_length=64, blank=True, default="")
    refresh_error = models.TextField(blank=True, default="")
    attempts = models.IntegerField(default=0)
    refreshed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            _choice("refresh_state", RefreshState, "discussion_refresh_state_valid"),
            _checked(
                models.Q(input_signature="") | models.Q(input_signature__regex=_SIGNATURE),
                "discussion_signature_format",
            ),
            _checked(
                LessThanOrEqual(Length("refresh_error"), MAX_REFRESH_ERROR_LENGTH),
                "discussion_error_length",
            ),
            _checked(models.Q(attempts__gte=0), "discussion_attempts_nonnegative"),
        ]


class DiscussionGeneration(models.Model):
    """One rebuild of a Story's Perspectives; at most one is current per Story."""

    story = _story(related_name="+")
    input_signature = models.CharField(max_length=64)
    model_key = models.CharField(max_length=MAX_MODEL_KEY_LENGTH)
    clustering_key = models.CharField(max_length=255)
    labeler_key = models.CharField(max_length=255)
    is_current = models.BooleanField(default=False)
    generated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            _checked(models.Q(input_signature__regex=_SIGNATURE), "generation_signature_format"),
            _nonempty("model_key", "generation_model_key_nonempty"),
            _nonempty("clustering_key", "generation_clustering_key_nonempty"),
            _nonempty("labeler_key", "generation_labeler_key_nonempty"),
            _unique(["story"], "generation_one_current", condition=models.Q(is_current=True)),
        ]


class PerspectiveLineage(models.Model):
    """The stable public identity of a Perspective across generations (D-5)."""

    story = _story(related_name="+")
    position = _enum_field(PositionValue)
    created_at = models.DateTimeField(default=timezone.now)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [_choice("position", PositionValue, "lineage_position_valid")]


class Perspective(models.Model):
    """A group of at least three same-position Opinions in one generation."""

    generation = models.ForeignKey(
        DiscussionGeneration, on_delete=models.CASCADE, db_index=False, related_name="perspectives"
    )
    lineage = models.ForeignKey(
        PerspectiveLineage, on_delete=models.PROTECT, db_index=False, related_name="perspectives"
    )
    position = _enum_field(PositionValue)
    label_terms = models.JSONField(default=list, blank=True)
    # The size at build time, for operator explanation only; never served.
    member_count = models.IntegerField()

    class Meta:
        constraints = [
            _choice("position", PositionValue, "perspective_position_valid"),
            _checked(
                _json_array_of_at_most("label_terms", MAX_LABEL_TERMS),
                "perspective_label_terms_shape",
            ),
            _checked(models.Q(member_count__gte=3), "perspective_member_count_min"),
            _unique(["generation", "lineage"], "perspective_generation_lineage_uniq"),
        ]

    def clean(self):
        super().clean()
        if self.position != self.lineage.position:
            raise ValidationError({"position": "A Perspective keeps its lineage's position."})
        if self.lineage.story_id != self.generation.story_id:
            raise ValidationError({"lineage": "The lineage belongs to another Story."})

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


class OpinionPerspective(models.Model):
    """Primary membership of one Opinion revision in one Perspective."""

    perspective = models.ForeignKey(
        Perspective, on_delete=models.CASCADE, db_index=False, related_name="memberships"
    )
    # Denormalized from the Perspective so one Opinion has one membership per generation.
    generation = models.ForeignKey(
        DiscussionGeneration, on_delete=models.CASCADE, db_index=False, related_name="+"
    )
    opinion = models.ForeignKey(Opinion, on_delete=models.CASCADE, db_index=False)
    opinion_revision = models.IntegerField()
    similarity = models.FloatField()
    representative_rank = models.SmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            _checked(models.Q(opinion_revision__gte=1), "membership_revision_positive"),
            _similarity("membership_similarity_range"),
            _checked(
                models.Q(representative_rank__isnull=True)
                | models.Q(
                    representative_rank__gte=1, representative_rank__lte=MAX_REPRESENTATIVES
                ),
                "membership_rank_range",
            ),
            _unique(["generation", "opinion"], "membership_generation_opinion_uniq"),
            _unique(
                ["perspective", "representative_rank"],
                "membership_perspective_rank_uniq",
                condition=models.Q(representative_rank__isnull=False),
            ),
        ]
        indexes = [
            models.Index(fields=["opinion"], name="opinions_member_opinion_idx"),
            models.Index(
                fields=["perspective", "-similarity", "opinion"],
                name="opinions_member_rank_idx",
            ),
        ]

    def clean(self):
        super().clean()
        if self.generation_id != self.perspective.generation_id:
            raise ValidationError(
                {"generation": "A membership shares its Perspective's generation."}
            )

    def save(self, *args, **kwargs):
        self.clean()
        return super().save(*args, **kwargs)


class PerspectiveRelation(models.Model):
    """A derived relation between two Perspectives of one generation (ADR-0018)."""

    generation = models.ForeignKey(
        DiscussionGeneration, on_delete=models.CASCADE, db_index=False, related_name="+"
    )
    source = models.ForeignKey(
        Perspective, on_delete=models.CASCADE, db_index=False, related_name="relations"
    )
    target = models.ForeignKey(
        Perspective, on_delete=models.CASCADE, db_index=False, related_name="relations_in"
    )
    kind = _enum_field(RelationKind)
    similarity = models.FloatField()

    class Meta:
        constraints = [
            _choice("kind", RelationKind, "relation_kind_valid"),
            _similarity("relation_similarity_range"),
            _checked(~models.Q(source=F("target")), "relation_distinct_ends"),
            _unique(["source", "kind"], "relation_source_kind_uniq"),
        ]
        indexes = [models.Index(fields=["target"], name="opinions_relation_target_idx")]
