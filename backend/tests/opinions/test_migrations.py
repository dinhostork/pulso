import uuid

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from news.models import Article, Story, StoryArticle
from opinions.models import (
    ContentReport,
    ModerationAction,
    Opinion,
    Position,
    PositionEvent,
    Reply,
    Representation,
)
from reading.models import Bookmark, FeedImpression


@pytest.mark.django_db(transaction=True)
def test_initial_migration_round_trip_preserves_existing_domains(make_story):
    user_model = get_user_model()
    user = user_model.objects.create_user(username="existing-participant")
    active, _ = make_story(10)
    archived, _ = make_story(11, status=Story.Status.ARCHIVED)
    Bookmark.objects.create(user=user, story=archived)
    now = timezone.now()
    FeedImpression.objects.create(
        user=user,
        story=active,
        original_story_id=active.pk,
        event_id=uuid.uuid4(),
        feed_session_id=uuid.uuid4(),
        position=0,
        surface="HOME_FEED",
        policy_version=1,
        occurred_at=now,
        received_at=now,
    )
    existing_models = (user_model, Story, Article, StoryArticle, Bookmark, FeedImpression)
    new_models = (
        Opinion,
        Position,
        PositionEvent,
        Reply,
        Representation,
        ContentReport,
        ModerationAction,
    )

    def existing_rows():
        return {model: list(model.objects.order_by("pk").values()) for model in existing_models}

    before = existing_rows()
    opinion_tables = {model._meta.db_table for model in new_models}
    leaf = MigrationExecutor(connection).loader.graph.leaf_nodes("opinions")[0]
    try:
        for target in (None, "0001_initial", None, "0001_initial"):
            MigrationExecutor(connection).migrate([("opinions", target)])
            tables = set(connection.introspection.table_names())
            assert tables & opinion_tables == (opinion_tables if target else set())
            assert existing_rows() == before
            if target:
                assert not any(model.objects.exists() for model in new_models)
    finally:
        # Later tests expect the full schema, including migrations after 0001.
        MigrationExecutor(connection).migrate([leaf])
