"""Opinion Core persistence; cross-row transitions belong to application services."""

from django.conf import settings
from django.db import models
from django.db.models.functions import Length, Trim
from django.db.models.lookups import GreaterThan, GreaterThanOrEqual, LessThanOrEqual

from .domain.lifecycle import ContentState, PositionEventKind, PositionState, PositionValue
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
                GreaterThan(Length(Trim("actor_label")), 0), "moderation_actor_label_nonblank"
            ),
        ]
