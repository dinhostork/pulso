"""`opinions/0002_opinion_engine` (#88) is additive and reversible next to Phase 4 data."""

import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from opinions.models import (
    ContentReport,
    DiscussionGeneration,
    DiscussionState,
    ModerationAction,
    Opinion,
    OpinionEmbedding,
    OpinionPerspective,
    Perspective,
    PerspectiveLineage,
    PerspectiveRelation,
    Position,
    PositionEvent,
    Reply,
    Representation,
)

PHASE_4 = (Position, PositionEvent, Opinion, Reply, Representation, ContentReport, ModerationAction)
ENGINE = (
    OpinionEmbedding,
    DiscussionState,
    DiscussionGeneration,
    PerspectiveLineage,
    Perspective,
    OpinionPerspective,
    PerspectiveRelation,
)


def _leaf():
    return MigrationExecutor(connection).loader.graph.leaf_nodes("opinions")[0]


@pytest.mark.django_db(transaction=True)
def test_engine_migration_round_trip_leaves_phase_4_rows_untouched(make_story):
    author, reader = (
        get_user_model().objects.create_user(username=name) for name in ("author", "reader")
    )
    story, _ = make_story(40)
    now = timezone.now()
    position = Position.objects.create(
        user=author, story=story, value="SUPPORT", state="ACTIVE", declared_at=now, changed_at=now
    )
    PositionEvent.objects.create(
        position=position, kind="DECLARED", to_value="SUPPORT", occurred_at=now
    )
    opinion = Opinion.objects.create(
        story=story,
        author=author,
        position="SUPPORT",
        body="Reason",
        state="PUBLISHED",
        client_request_id=uuid.uuid4(),
        state_changed_at=now,
    )
    Reply.objects.create(
        opinion=opinion,
        author=reader,
        body="Response",
        state="PUBLISHED",
        client_request_id=uuid.uuid4(),
        state_changed_at=now,
    )
    Representation.objects.create(opinion=opinion, user=reader, opinion_revision=1)
    ContentReport.objects.create(
        opinion=opinion,
        reporter=reader,
        state="OPEN",
        reason="OTHER",
        target_revision=1,
        body_snapshot="Reason",
    )
    ModerationAction.objects.create(opinion=opinion, action="DISMISS_REPORTS", actor_label="op")

    def phase_4_rows():
        return {model: list(model.objects.order_by("pk").values()) for model in PHASE_4}

    before = phase_4_rows()
    engine_tables = {model._meta.db_table for model in ENGINE}
    leaf = _leaf()
    try:
        for target in ("0001_initial", "0002_opinion_engine", "0001_initial"):
            MigrationExecutor(connection).migrate([("opinions", target)])
            tables = set(connection.introspection.table_names())
            created = target == "0002_opinion_engine"
            assert tables & engine_tables == (engine_tables if created else set())
            assert phase_4_rows() == before
    finally:
        MigrationExecutor(connection).migrate([leaf])

    assert engine_tables <= set(connection.introspection.table_names())
    assert phase_4_rows() == before
