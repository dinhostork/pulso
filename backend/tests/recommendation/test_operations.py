"""Operator commands (#141): integrity, explanation, comparison and rebuild."""

from datetime import UTC, datetime, timedelta
from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from news.application import ranking_reads
from news.models import Story, StoryEmbedding
from opinions.models import Position
from reading.models import Bookmark, FeedImpression, ReadingEvent
from recommendation.application import integrity, profiles
from recommendation.application.dismissals import dismiss_story
from recommendation.application.preferences import update_preferences
from recommendation.application.profiles import rebuild_profile
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.evaluation.personas import corpus_vectors
from recommendation.evaluation.ranking_corpus import read_corpus
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    InterestSelection,
    RecommendationPreference,
    StoryDismissal,
)
from semantic.local_embeddings import LocalEmbeddingProvider
from tests.recommendation.test_ranking_signals import (
    make_event,
    make_impression,
    make_vector,
    story_with,
)

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
DAY = timedelta(days=1)
PRIVATE = (
    RecommendationPreference,
    InterestSelection,
    StoryDismissal,
    InterestProfile,
    InterestProfileEntry,
    Bookmark,
    Position,
    ReadingEvent,
    FeedImpression,
)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr("django.utils.timezone.now", lambda: state["now"])
    return state


@pytest.fixture
def local_model(monkeypatch):
    """News uses the pinned local model, so the area vectors and the ranking model apply."""

    monkeypatch.setattr(ranking_reads, "configured_provider", lambda: LocalEmbeddingProvider)
    return LocalEmbeddingProvider.identity.model_key


def make_reader(name="reader", *, areas=()):
    user = get_user_model().objects.create_user(username=name)
    update_preferences(user.pk, areas=areas, acknowledge_notice=True)
    return user


@pytest.fixture
def reader():
    return make_reader(areas=[InterestArea.HEALTH])


def join(user, story, value="SUPPORT"):
    return Position.objects.create(
        user=user, story=story, value=value, state="ACTIVE", declared_at=NOW, changed_at=NOW
    )


def rows():
    return [list(model.objects.order_by("pk").values()) for model in PRIVATE]


def run(command, *arguments):
    """The lines a command prints. It must read only, unless `--apply` is given."""

    out, before = StringIO(), rows()
    with CaptureQueriesContext(connection) as captured:
        call_command(command, *arguments, stdout=out)
    if "--apply" not in arguments:
        assert {item["sql"].split()[0] for item in captured} <= {"BEGIN", "SET", "SELECT", "COMMIT"}
        assert rows() == before
    return out.getvalue().splitlines()


# --- integrity -----------------------------------------------------------------------

ERRORS = (
    "profile_entry_without_signal",
    "profile_entry_past_its_window",
    "profile_entry_different_from_signal",
    "profile_of_account_paused_too_long",
    "profile_past_retention",
    "dismissal_past_retention",
    "reading_event_past_retention",
    "feed_impression_past_retention",
    "unknown_area",
    "ranking_model_unusable",
    "area_vectors_missing",
)
INFORMATION = ("stale_profile", "active_account_without_recent_profile")


def audit():
    """The findings above 0, after checking that the exit code agrees."""

    before = rows()
    errors, information = integrity.audit()
    assert (tuple(errors), tuple(information)) == (ERRORS, INFORMATION)
    assert rows() == before
    out = StringIO()
    if any(errors.values()):
        with pytest.raises(CommandError):
            call_command("recommendation_integrity", stdout=out)
    else:
        call_command("recommendation_integrity", stdout=out)
    everything = {**errors, **information}
    assert out.getvalue().splitlines() == [f"{name}={n}" for name, n in everything.items()]
    return {name: count for name, count in everything.items() if count}


with_local_model = pytest.mark.usefixtures("local_model")


def with_every_signal(reader):
    saved, discussed, opened = story_with(), story_with(), story_with()
    Bookmark.objects.create(user=reader, story=saved)
    join(reader, discussed)
    make_event(reader, opened, at=NOW)
    return saved, discussed, opened


@with_local_model
def test_consistent_rows_have_no_finding(reader):
    with_every_signal(reader)
    dismiss_story(user_id=reader.pk, story_id=story_with().pk)
    rebuild_profile(reader.pk)
    paused = make_reader("paused")
    rebuild_profile(paused.pk)
    update_preferences(paused.pk, state=PreferenceState.PAUSED)
    assert audit() == {}
    assert run("recommendation_integrity") == [f"{name}=0" for name in (*ERRORS, *INFORMATION)]


@with_local_model
def test_an_undone_signal_is_an_error_only_when_no_sweep_removed_it_for_a_day(reader, clock):
    with_every_signal(reader)
    rebuild_profile(reader.pk)
    Bookmark.objects.all().delete()
    Position.objects.all().delete()
    update_preferences(reader.pk, areas=[])
    clock["now"] = NOW + DAY
    assert audit() == {"stale_profile": 1}
    clock["now"] = NOW + DAY + timedelta(seconds=1)
    assert audit() == {
        "profile_entry_without_signal": 3,
        "stale_profile": 1,
        "active_account_without_recent_profile": 1,
    }
    rebuild_profile(reader.pk)
    assert audit() == {}


@with_local_model
def test_a_profile_that_claims_to_be_current_is_checked_at_once(reader):
    saved, *_ = with_every_signal(reader)
    rebuild_profile(reader.pk)
    entry = InterestProfileEntry.objects.get(kind="SAVED")
    # An entry for a Story this account never touched.
    InterestProfileEntry.objects.filter(pk=entry.pk).update(story=story_with())
    assert audit() == {
        "profile_entry_without_signal": 1,
        "profile_entry_different_from_signal": 1,
    }
    InterestProfileEntry.objects.filter(pk=entry.pk).update(story=saved, base_weight=0.5)
    assert audit() == {"profile_entry_different_from_signal": 1}
    entry.delete()
    assert audit() == {"profile_entry_different_from_signal": 1}


@with_local_model
def test_an_entry_on_an_expired_event_is_found(reader, clock):
    make_event(reader, story_with(), at=NOW - timedelta(days=29))
    rebuild_profile(reader.pk)
    clock["now"] = NOW + DAY + timedelta(minutes=1)
    assert audit() == {
        "profile_entry_past_its_window": 1,
        "stale_profile": 1,
        "active_account_without_recent_profile": 1,
    }


@with_local_model
def test_a_signal_left_out_of_a_full_profile_is_not_a_missing_signal(reader, clock):
    for _ in range(50):
        Bookmark.objects.create(user=reader, story=story_with())
    rebuild_profile(reader.pk)
    clock["now"] = NOW + 2 * DAY
    for _ in range(3):
        Bookmark.objects.create(user=reader, story=story_with())
    assert audit() == {"stale_profile": 1, "active_account_without_recent_profile": 1}


@with_local_model
def test_rows_that_should_have_been_pruned_are_found_after_a_day_of_grace(reader, clock):
    story = story_with()
    rebuild_profile(reader.pk)
    update_preferences(reader.pk, state=PreferenceState.PAUSED)
    dismissing = make_reader("dismissing")
    dismiss_story(user_id=dismissing.pk, story_id=story.pk)
    abandoned = make_reader("abandoned")
    rebuild_profile(abandoned.pk)
    RecommendationPreference.objects.filter(user=abandoned).update(notice_version=99)
    make_event(dismissing, story, at=NOW)
    make_impression(dismissing, story, at=NOW)
    make_impression(dismissing, story, at=NOW, surface="HOME_FEED")
    for model in (ReadingEvent, FeedImpression):
        model.objects.update(received_at=NOW)

    clock["now"] = NOW + 31 * DAY
    assert set(audit()) <= set(INFORMATION)
    clock["now"] = NOW + 31 * DAY + timedelta(seconds=1)
    found = audit()
    assert {name: found[name] for name in found if name in ERRORS} == {
        "profile_of_account_paused_too_long": 1,
        "profile_past_retention": 1,
        "reading_event_past_retention": 1,
        "feed_impression_past_retention": 2,
    }
    clock["now"] = NOW + 91 * DAY + timedelta(seconds=1)
    assert audit()["dismissal_past_retention"] == 1


@with_local_model
def test_an_unknown_area_is_found_and_does_not_stop_the_audit(reader):
    """The database refuses one, so the test drops the constraints and puts them back."""

    rebuild_profile(reader.pk)
    other = make_reader("other")
    rebuild_profile(other.pk)
    checks = [
        (model, constraint)
        for model in (InterestSelection, InterestProfileEntry)
        for constraint in model._meta.constraints
        if constraint.name.endswith("area_valid")
    ]
    assert len(checks) == 2
    with connection.schema_editor() as editor:
        for model, constraint in checks:
            editor.remove_constraint(model, constraint)
    try:
        InterestSelection.objects.update(area="GARDENING")
        InterestProfileEntry.objects.update(area="GARDENING")
        assert audit() == {"unknown_area": 2}
    finally:
        InterestSelection.objects.all().delete()
        InterestProfileEntry.objects.all().delete()
        with connection.schema_editor() as editor:
            for model, constraint in checks:
                editor.add_constraint(model, constraint)


def test_files_that_do_not_fit_the_configured_embedding_model_are_found(settings):
    # The test settings embed with the deterministic provider, which has neither file.
    assert audit() == {"ranking_model_unusable": 1, "area_vectors_missing": 1}
    settings.RECOMMENDATION_RANKER = "rule"
    assert audit() == {"area_vectors_missing": 1}


@with_local_model
def test_the_audit_reads_every_account_in_bounded_batches(monkeypatch):
    monkeypatch.setattr(integrity, "BATCH_SIZE", 2)
    readers = [make_reader(f"reader-{number}") for number in range(5)]
    for reader in readers:
        Bookmark.objects.create(user=reader, story=story_with())
        rebuild_profile(reader.pk)
    InterestProfileEntry.objects.update(base_weight=0.5)
    assert audit() == {"profile_entry_different_from_signal": 5}


# --- explain -------------------------------------------------------------------------


def test_explain_shows_counts_and_content_only_when_asked(reader):
    saved, discussed, opened = with_every_signal(reader)
    dismissed = story_with()
    dismiss_story(user_id=reader.pk, story_id=dismissed.pk)
    for story in (saved, discussed, opened):
        make_vector(story)
    for _ in range(3):
        make_impression(reader, opened)

    lines = run("recommendation_explain", "--user", "reader")
    assert lines[:4] == [
        "state=ACTIVE notice_seen=yes refused=-",
        "profile=built_in_memory",
        "area_signals=1 saved_signals=1 discussed_signals=1 read_signals=1 "
        "without_vector_signals=0 dismissed_signals=1 repeatedly_shown_signals=1",
        "candidates=4 ordered=3 personalized=yes ranker=rule fallback_reason=other_embedding_model",
    ]
    assert lines[4].startswith("ranking_key=rule-v1:")
    assert [text.split()[0] for text in lines[5:]] == [
        "slot=AFFINITY",
        "slot=RECENT",
        "slot=EXPLORATION",
    ]
    assert not any(word in "\n".join(lines) for word in ("story_id", "HEALTH", "SIMILAR"))

    rebuild_profile(reader.pk)
    content = run("recommendation_explain", "--user", "reader", "--show-content")
    assert content[1] == "profile=current"
    assert content[8:13] == [
        "signal=AREA area=HEALTH",
        f"signal=SAVED story_id={saved.pk}",
        f"signal=DISCUSSED story_id={discussed.pk}",
        f"signal=READ story_id={opened.pk}",
        f"signal=DISMISSED story_id={dismissed.pk}",
    ]
    assert len(content) == 16
    assert all(text.startswith(f"place={n} ") for n, text in enumerate(content[13:], 1))


def test_no_command_shows_a_position_an_opinion_or_a_reading_time(reader):
    story = story_with()
    position = join(reader, story)
    make_event(reader, story, kind="STORY_READ", bucket="OVER_120S")
    arguments = ("recommendation_explain", "--user", "reader", "--show-content")
    long_read = run(*arguments)
    Position.objects.filter(pk=position.pk).update(value="OPPOSE")
    assert run(*arguments) == long_read
    text = "\n".join(long_read + run("recommendation_rebuild", "--user", "reader"))
    for word in ("SUPPORT", "OPPOSE", "120", "30", "weight", "reader", str(NOW.year)):
        assert word not in text


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            {"state": PreferenceState.PAUSED},
            "state=PAUSED notice_seen=yes refused=personalization_paused",
        ),
        ({}, "state=ACTIVE notice_seen=no refused=notice_required"),
    ],
)
def test_explain_reads_no_signal_of_an_account_that_gets_no_order(
    reader, settings, change, expected
):
    if change:
        update_preferences(reader.pk, **change)
    else:
        settings.RECOMMENDATION_NOTICE_VERSION = 2
    with CaptureQueriesContext(connection) as captured:
        call_command(
            "recommendation_explain",
            "--user",
            "reader",
            "--show-content",
            stdout=(out := StringIO()),
        )
    assert out.getvalue().splitlines() == [expected]
    read = " ".join(item["sql"] for item in captured)
    assert not any(table in read for table in ("reading_", "opinions_", "news_", "interest"))


def test_an_unknown_username_is_refused():
    for command in ("recommendation_explain", "recommendation_rebuild"):
        with pytest.raises(CommandError, match="No account"):
            call_command(command, "--user", "nobody")


# --- compare -------------------------------------------------------------------------


@pytest.fixture
def local_stories(local_model):
    """The corpus candidates as real rows, so the personas mean something here."""

    corpus = read_corpus()
    vectors = corpus_vectors(corpus)
    stories = {}
    for story in corpus.candidates[::2]:
        at = NOW - timedelta(hours=story.published_hours_ago)
        row = story_with(created_at=at, last_published_at=at)
        StoryEmbedding.objects.create(
            story=row,
            model_key=local_model,
            dimension=384,
            vector=list(vectors[story.id]),
            member_count=1,
        )
        stories[row.pk] = story
    return stories


def test_compare_shows_the_three_orders_side_by_side(local_stories):
    persona = read_corpus().persona("gadget-reader")
    accounts = get_user_model().objects.count()
    lines = run("recommendation_compare", "--persona", persona.id, "--limit", "10")
    assert get_user_model().objects.count() == accounts
    assert lines[0].startswith(f"persona={persona.id} interests=")
    assert sum(text.startswith("fictional_signal=") for text in lines) == len(persona.signals)
    places = [dict(p.split("=", 1) for p in t.split()) for t in lines if t.startswith("place=")]
    latest = list(Story.objects.order_by("-created_at", "-pk").values_list("pk", flat=True)[:10])
    assert [int(place["latest"]) for place in places] == latest
    for name in ("rule", "model"):
        ids = [int(place[name].split(":")[0]) for place in places]
        assert len(set(ids)) == 10 and set(ids) <= set(local_stories)
        liked = [set(local_stories[pk].areas) & set(persona.interests) for pk in ids]
        assert sum(map(bool, liked)) > sum(
            bool(set(local_stories[pk].areas) & set(persona.interests)) for pk in latest
        )
    titles = [text for text in lines if text.startswith("story_id=")]
    shown = {int(place[n].split(":")[0]) for place in places for n in ("latest", "rule", "model")}
    assert len(titles) == len(shown)
    assert lines == run("recommendation_compare", "--persona", persona.id, "--limit", "10")


def test_compare_reads_no_private_table(local_stories):
    """It runs on a database that has only News data, such as a developer's copy."""

    with CaptureQueriesContext(connection) as captured:
        call_command("recommendation_compare", "--persona", "newcomer", stdout=StringIO())
    read = " ".join(item["sql"] for item in captured)
    assert "news_story" in read
    assert not any(t in read for t in ("recommendation_", "reading_", "opinions_", "accounts_"))


def test_compare_refuses_what_it_cannot_answer():
    with pytest.raises(CommandError, match="Choose one of: gadget-reader, "):
        call_command("recommendation_compare", "--persona", "nobody")
    for limit in ("0", "51"):
        with pytest.raises(CommandError, match="--limit"):
            call_command("recommendation_compare", "--persona", "newcomer", "--limit", limit)
    with pytest.raises(CommandError, match="News uses deterministic"):
        call_command("recommendation_compare", "--persona", "newcomer")


# --- rebuild -------------------------------------------------------------------------


def test_rebuild_is_a_dry_run_unless_applied(reader):
    with_every_signal(reader)
    other, paused = make_reader("other"), make_reader("paused")
    rebuild_profile(other.pk)
    update_preferences(paused.pk, state=PreferenceState.PAUSED)

    dry = run("recommendation_rebuild", "--all")
    assert dry == ["mode=dry_run accounts=2 rebuilt=1 unchanged=1 superseded=0 inactive=0 failed=0"]
    assert run("recommendation_rebuild", "--user", "paused") == [
        "mode=dry_run accounts=1 rebuilt=0 unchanged=0 superseded=0 inactive=1 failed=0"
    ]
    assert run("recommendation_rebuild", "--all", "--apply") == [dry[0].replace("dry_run", "apply")]
    assert InterestProfile.objects.count() == 2
    assert run("recommendation_rebuild", "--user", "reader", "--apply") == [
        "mode=apply accounts=1 rebuilt=0 unchanged=1 superseded=0 inactive=0 failed=0"
    ]


def test_the_dry_run_predicts_what_a_rebuild_does(reader):
    with_every_signal(reader)
    steps = (
        lambda: None,
        lambda: None,
        lambda: InterestProfileEntry.objects.filter(kind="SAVED").delete(),
        lambda: Bookmark.objects.all().delete(),
        lambda: update_preferences(reader.pk, state=PreferenceState.PAUSED),
    )
    for change in steps:
        change()
        assert profiles.preview_rebuild(reader.pk) == rebuild_profile(reader.pk)


def test_rebuild_needs_a_target_and_reports_failures_without_an_account(reader, monkeypatch):
    for arguments in ([], ["--all", "--user", "reader"]):
        with pytest.raises(CommandError):
            call_command("recommendation_rebuild", *arguments)

    def fail(user_id):
        raise RuntimeError(f"account {user_id}")

    monkeypatch.setattr(profiles, "rebuild_profile", fail)
    out = StringIO()
    with pytest.raises(CommandError, match="Some profiles could not be rebuilt"):
        call_command("recommendation_rebuild", "--all", "--apply", stdout=out)
    assert out.getvalue().splitlines()[0].endswith("inactive=0 failed=1")
