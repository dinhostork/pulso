"""Recommendation schema (#127): constraints, cascades and the exact stored columns."""

import json
from pathlib import Path

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from news.models import Story
from recommendation.domain.areas import InterestArea
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)
from tests.recommendation.rows import make_entry, make_every_row, make_profile

MODELS = (
    RecommendationPreference,
    InterestSelection,
    StoryDismissal,
    InterestProfile,
    InterestProfileEntry,
)
CONTRACTS = Path(__file__).resolve().parents[3] / "docs" / "contracts" / "recommendation"


@pytest.fixture
def reader(db):
    return get_user_model().objects.create_user(username="reader")


def rejected(constraint, create, *args, **kwargs):
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        create(*args, **kwargs)


# --- what may be stored --------------------------------------------------------------


def test_stored_columns_are_exactly_the_documented_ones():
    """A new column needs a decision: it may not hold a position, text, URL or vector."""

    columns = {
        model.__name__: {
            field.column: field.get_internal_type() for field in model._meta.local_concrete_fields
        }
        for model in apps.get_app_config("recommendation").get_models()
    }
    assert columns == {
        "RecommendationPreference": {
            "id": "BigAutoField",
            "user_id": "OneToOneField",
            "state": "CharField",
            "paused_at": "DateTimeField",
            "notice_version": "PositiveSmallIntegerField",
            "notice_seen_at": "DateTimeField",
            "signals_since": "DateTimeField",
        },
        "InterestSelection": {
            "id": "BigAutoField",
            "user_id": "ForeignKey",
            "area": "CharField",
        },
        "StoryDismissal": {
            "id": "BigAutoField",
            "user_id": "ForeignKey",
            "story_id": "ForeignKey",
            "created_at": "DateTimeField",
        },
        "InterestProfile": {
            "id": "BigAutoField",
            "user_id": "OneToOneField",
            "input_signature": "CharField",
            "profile_key": "CharField",
            "computed_at": "DateTimeField",
        },
        "InterestProfileEntry": {
            "id": "BigAutoField",
            "profile_id": "ForeignKey",
            "kind": "CharField",
            "area": "CharField",
            "story_id": "ForeignKey",
            "base_weight": "FloatField",
            "evidence_at": "DateTimeField",
        },
    }


def test_relations_reach_only_accounts_stories_and_the_profile_without_reverse_access():
    targets = {
        field.related_model
        for model in MODELS
        for field in model._meta.local_concrete_fields
        if field.is_relation
    }
    assert targets == {get_user_model(), Story, InterestProfile}
    for outside in (get_user_model(), Story):
        reachable = {relation.related_model for relation in outside._meta.related_objects}
        assert not reachable & set(MODELS)


def test_areas_match_the_contract_in_order():
    available = json.loads((CONTRACTS / "preferences-default.json").read_text())["available_areas"]
    assert [area.value for area in InterestArea] == available


# --- constraints ---------------------------------------------------------------------


def test_a_new_preference_is_active_with_the_notice_unseen(reader):
    preference = RecommendationPreference.objects.create(user=reader)
    preference.refresh_from_db()
    assert preference.state == "ACTIVE"
    assert preference.paused_at is preference.notice_version is None
    assert preference.notice_seen_at is preference.signals_since is None


@pytest.mark.parametrize(
    ("constraint", "values"),
    [
        ("preference_paused_at_valid", {"state": "PAUSED"}),
        ("preference_paused_at_valid", {"state": "ACTIVE", "paused_at": True}),
        ("preference_paused_at_valid", {"state": "OFF"}),
        ("preference_notice_valid", {"notice_version": 1}),
        ("preference_notice_valid", {"notice_seen_at": True}),
        ("preference_notice_valid", {"notice_version": 0, "notice_seen_at": True}),
    ],
)
def test_preference_rejects_an_incoherent_state(reader, constraint, values):
    values = {key: timezone.now() if value is True else value for key, value in values.items()}
    rejected(constraint, RecommendationPreference.objects.create, user=reader, **values)


def test_preference_accepts_paused_and_acknowledged(reader):
    now = timezone.now()
    RecommendationPreference.objects.create(
        user=reader, state="PAUSED", paused_at=now, notice_version=1, notice_seen_at=now
    )
    rejected("user_id", RecommendationPreference.objects.create, user=reader)


def test_selection_rejects_an_unknown_or_repeated_area(reader):
    create = InterestSelection.objects.create
    for area in InterestArea:
        create(user=reader, area=area)
    rejected("selection_user_area_uniq", create, user=reader, area="HEALTH")
    rejected("selection_area_valid", create, user=reader, area="GOSSIP")


def test_a_story_is_dismissed_once_per_account(reader, make_story):
    story, _ = make_story(1)
    StoryDismissal.objects.create(user=reader, story=story)
    rejected("dismissal_user_story_uniq", StoryDismissal.objects.create, user=reader, story=story)
    other = get_user_model().objects.create_user(username="other")
    StoryDismissal.objects.create(user=other, story=story)


def test_profile_is_single_and_carries_valid_keys(reader):
    rejected("profile_signature_valid", make_profile, reader, input_signature="A" * 64)
    rejected("profile_signature_valid", make_profile, reader, input_signature="a" * 63)
    rejected("profile_key_not_empty", make_profile, reader, profile_key="")
    make_profile(reader)
    rejected("user_id", make_profile, reader)


def test_entry_needs_exactly_the_target_of_its_kind(reader, make_story):
    profile, (story, _) = make_profile(reader), make_story(1)
    now = timezone.now()
    for changes in (
        {"kind": "SAVED"},
        {"kind": "AREA", "evidence_at": None},
        {"kind": "SAVED", "story": story, "area": "HEALTH", "evidence_at": now},
        {"kind": "AREA", "story": story, "area": "HEALTH"},
        {"kind": "AREA", "story": story, "evidence_at": None},
        {"kind": "SAVED", "area": "HEALTH", "evidence_at": now},
        {"kind": "SAVED", "story": story, "evidence_at": None},
        {"kind": "AREA", "area": "HEALTH", "evidence_at": now},
        {"kind": "LIKED", "story": story},
    ):
        rejected("entry_one_target", make_entry, profile, **changes)
    rejected("entry_area_valid", make_entry, profile, area="GOSSIP")


@pytest.mark.parametrize("weight", [0, -0.5, 1.01, float("nan"), float("inf")])
def test_entry_weight_is_bounded(reader, weight):
    rejected(
        "entry_weight_valid", make_entry, make_profile(reader), area="HEALTH", base_weight=weight
    )


def test_entry_is_unique_per_target_and_kind(reader, make_story):
    profile, (story, _) = make_profile(reader), make_story(1)
    make_entry(profile, area="HEALTH")
    make_entry(profile, area="TECHNOLOGY")
    for kind in ("SAVED", "DISCUSSED", "READ"):
        make_entry(profile, story=story, kind=kind)
    rejected("entry_profile_area_uniq", make_entry, profile, area="HEALTH")
    rejected("entry_profile_kind_story_uniq", make_entry, profile, story=story, kind="READ")


# --- cascades and migration ----------------------------------------------------------


def test_deleting_a_story_removes_only_the_signals_that_point_at_it(reader, make_story):
    story, _ = make_story(1)
    make_every_row(reader, story)
    story.delete()
    assert not StoryDismissal.objects.exists()
    assert [entry.kind for entry in InterestProfileEntry.objects.all()] == ["AREA"]
    assert RecommendationPreference.objects.count() == InterestProfile.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_migration_round_trip_leaves_other_modules_untouched(make_story):
    reader = get_user_model().objects.create_user(username="reader")
    story, _ = make_story(1)
    make_every_row(reader, story)
    tables = {model._meta.db_table for model in MODELS}
    leaf = MigrationExecutor(connection).loader.graph.leaf_nodes("recommendation")[0]
    before = set(connection.introspection.table_names())
    try:
        MigrationExecutor(connection).migrate([("recommendation", None)])
        assert set(connection.introspection.table_names()) == before - tables
        assert get_user_model().objects.filter(pk=reader.pk).exists()
        assert Story.objects.filter(pk=story.pk).exists()
    finally:
        MigrationExecutor(connection).migrate([leaf])
    assert set(connection.introspection.table_names()) == before
    assert not RecommendationPreference.objects.exists()
