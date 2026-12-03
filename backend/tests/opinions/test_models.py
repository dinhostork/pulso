import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from news.models import Story
from opinions.models import (
    ContentReport,
    ModerationAction,
    Opinion,
    Position,
    PositionEvent,
    Reply,
    Representation,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def data():
    user_model = get_user_model()
    user = user_model.objects.create_user(username="participant")
    other = user_model.objects.create_user(username="other-participant")
    story = Story.objects.create(language="en")
    another_story = Story.objects.create(language="en")
    now = timezone.now()

    def request_id():
        return uuid.uuid4()

    position = Position.objects.create(
        user=user, story=story, value="SUPPORT", state="ACTIVE", declared_at=now, changed_at=now
    )
    opinion = Opinion.objects.create(
        story=story,
        author=user,
        position="SUPPORT",
        body="Reason",
        state="PUBLISHED",
        client_request_id=request_id(),
        state_changed_at=now,
    )
    reply = Reply.objects.create(
        opinion=opinion,
        author=other,
        body="Response",
        state="PUBLISHED",
        client_request_id=request_id(),
        state_changed_at=now,
    )
    return {
        "user": user,
        "other": other,
        "now": now,
        "story": story,
        "another_story": another_story,
        "position": position,
        "opinion": opinion,
        "reply": reply,
        "uuid": request_id,
    }


CASES = [
    (Position, "position_user_story_uniq", {}),
    (Position, "position_value_valid", {"user": "other", "value": "INVALID"}),
    (Position, "position_state_valid", {"user": "other", "state": "BAD"}),
    (PositionEvent, "position_event_kind_valid", {"kind": "BAD"}),
    (PositionEvent, "position_event_from_valid", {"from_value": "BAD"}),
    (PositionEvent, "position_event_to_valid", {"to_value": "BAD"}),
    (Opinion, "opinion_state_valid", {"state": "BAD"}),
    (Opinion, "opinion_revision_positive", {"revision": 0}),
    (Opinion, "opinion_live_content", {"body": ""}),
    (Opinion, "opinion_live_content", {"body": "x" * 501}),
    (Opinion, "opinion_live_content", {"position": None}),
    (Opinion, "opinion_purged_content", {"state": "DELETED", "position": None}),
    (Opinion, "opinion_purged_content", {"state": "DELETED", "body": ""}),
    (Opinion, "opinion_live_author", {"author": None}),
    (
        Opinion,
        "opinion_author_request_uniq",
        {"author": "user", "client_request_id": "current_opinion_key"},
    ),
    (Opinion, "opinion_position_valid", {"position": "BAD"}),
    (Opinion, "opinion_live_author_story_uniq", {"author": "user", "story": "story"}),
    (Reply, "reply_state_valid", {"state": "BAD"}),
    (Reply, "reply_revision_positive", {"revision": 0}),
    (Reply, "reply_live_content", {"body": ""}),
    (Reply, "reply_live_content", {"body": "x" * 501}),
    (Reply, "reply_purged_content", {"state": "DELETED"}),
    (Reply, "reply_live_author", {"author": None}),
    (Reply, "reply_author_request_uniq", {"client_request_id": "current_reply_key"}),
    (Representation, "representation_revision_positive", {"opinion_revision": 0}),
    (Representation, "representation_opinion_user_uniq", {}),
    (ContentReport, "report_one_target", {"opinion": None}),
    (ContentReport, "report_one_target", {"reply": "reply"}),
    (ContentReport, "report_reason_valid", {"reason": "BAD"}),
    (
        ContentReport,
        "report_state_valid",
        {"state": "BAD", "resolution": "ACTIONED", "body_snapshot": ""},
    ),
    (
        ContentReport,
        "report_resolution_valid",
        {"state": "RESOLVED", "resolution": "BAD", "body_snapshot": ""},
    ),
    (ContentReport, "report_resolution_state", {"resolution": "ACTIONED"}),
    (ContentReport, "report_resolution_state", {"state": "RESOLVED", "body_snapshot": ""}),
    (ContentReport, "report_revision_positive", {"target_revision": 0}),
    (ContentReport, "report_snapshot_length", {"body_snapshot": "x" * 501}),
    (ContentReport, "report_snapshot_open_only", {"state": "RESOLVED", "resolution": "ACTIONED"}),
    (ContentReport, "report_reporter_opinion_uniq", {}),
    (ContentReport, "report_reporter_reply_uniq", {"opinion": None, "reply": "reply"}),
    (ModerationAction, "moderation_one_target", {"opinion": None}),
    (ModerationAction, "moderation_one_target", {"reply": "reply"}),
    (ModerationAction, "moderation_one_target", {"target_user": "user"}),
    (ModerationAction, "moderation_action_valid", {"action": "BAD"}),
    (ModerationAction, "moderation_note_length", {"note": "x" * 501}),
    (ModerationAction, "moderation_actor_label_nonblank", {"actor_label": ""}),
    (ModerationAction, "moderation_actor_label_nonblank", {"actor_label": " \t\n "}),
]


def test_matrix_covers_every_declared_constraint():
    models_under_test = {model for model, _, _ in CASES}
    assert {f"opinions_{name}" for _, name, _ in CASES} == {
        constraint.name
        for model in models_under_test
        for constraint in model._meta.constraints
        if isinstance(constraint, (models.CheckConstraint, models.UniqueConstraint))
    }


@pytest.mark.parametrize(("model", "constraint", "override"), CASES, ids=[row[1] for row in CASES])
def test_database_rejects_invalid_rows(data, model, constraint, override):
    context = {
        **data,
        "current_opinion_key": data["opinion"].client_request_id,
        "current_reply_key": data["reply"].client_request_id,
    }
    defaults = {
        Position: dict(
            user=data["user"],
            story=data["story"],
            value="SUPPORT",
            state="ACTIVE",
            declared_at=data["now"],
            changed_at=data["now"],
        ),
        PositionEvent: dict(
            position=data["position"], kind="DECLARED", to_value="SUPPORT", occurred_at=data["now"]
        ),
        Opinion: dict(
            story=data["another_story"],
            author=data["other"],
            position="PARTIAL",
            body="Another reason",
            state="PUBLISHED",
            client_request_id=data["uuid"](),
            state_changed_at=data["now"],
        ),
        Reply: dict(
            opinion=data["opinion"],
            author=data["other"],
            body="Another reply",
            state="PUBLISHED",
            client_request_id=data["uuid"](),
            state_changed_at=data["now"],
        ),
        Representation: dict(opinion=data["opinion"], user=data["other"], opinion_revision=1),
        ContentReport: dict(
            opinion=data["opinion"],
            reporter=data["other"],
            state="OPEN",
            reason="OTHER",
            target_revision=1,
            body_snapshot="Reported body",
        ),
        ModerationAction: dict(opinion=data["opinion"], action="REMOVE", actor_label="operator"),
    }
    fields = defaults[model] | {
        k: context.get(v, v) if isinstance(v, str) else v for k, v in override.items()
    }
    if constraint in {
        "representation_opinion_user_uniq",
        "report_reporter_opinion_uniq",
        "report_reporter_reply_uniq",
    }:
        model.objects.create(**fields)
    with pytest.raises(IntegrityError) as exc, transaction.atomic():
        model.objects.create(**fields)
    assert exc.value.__cause__.diag.constraint_name == f"opinions_{constraint}"


def test_only_deleted_opinions_release_the_live_author_story_slot(data):
    opinion = data["opinion"]
    Opinion.objects.create(
        story=data["story"],
        author=data["user"],
        body="",
        state="DELETED",
        client_request_id=data["uuid"](),
        state_changed_at=data["now"],
    )
    opinion.state = "REMOVED"
    opinion.save(update_fields=["state"])
    with pytest.raises(IntegrityError) as exc, transaction.atomic():
        Opinion.objects.create(
            story=data["story"],
            author=data["user"],
            position="SUPPORT",
            body="New reason",
            state="PUBLISHED",
            client_request_id=data["uuid"](),
            state_changed_at=data["now"],
        )
    assert exc.value.__cause__.diag.constraint_name == "opinions_opinion_live_author_story_uniq"


def test_story_is_protected_by_position_and_by_opinion(data):
    with pytest.raises(ProtectedError) as exc:
        data["story"].delete()
    assert set(exc.value.protected_objects) == {data["position"], data["opinion"]}


@pytest.mark.parametrize(("owner", "constraint"), [("user", "opinion"), ("other", "reply")])
def test_deleting_account_cannot_orphan_live_content(data, owner, constraint):
    uid = data[owner].pk
    before = {m: list(m.objects.values()) for m in (Position, Opinion, Reply)}
    with pytest.raises(IntegrityError) as exc, transaction.atomic():
        data[owner].delete()
    assert exc.value.__cause__.diag.constraint_name == f"opinions_{constraint}_live_author"
    assert get_user_model().objects.filter(pk=uid).exists()
    assert {m: list(m.objects.values()) for m in before} == before


def test_deleting_account_preserves_erased_tombstones_and_cascades_private_state(data):
    uid = data["user"].pk
    opinion_pk = data["opinion"].pk
    reply_pk = data["reply"].pk
    Opinion.objects.filter(pk=opinion_pk).update(body="", position=None, state="DELETED")
    Reply.objects.filter(pk=reply_pk).update(author_id=uid, body="", state="DELETED")
    PositionEvent.objects.create(
        position=data["position"], kind="DECLARED", occurred_at=data["now"]
    )
    Representation.objects.create(opinion=data["opinion"], user_id=uid, opinion_revision=1)

    data["user"].delete()

    assert not Position.objects.exists()
    assert not PositionEvent.objects.exists()
    assert not Representation.objects.exists()
    assert Opinion.objects.get(pk=opinion_pk).author_id is None
    assert Reply.objects.get(pk=reply_pk).author_id is None
