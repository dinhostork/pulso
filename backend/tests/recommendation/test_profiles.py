"""Stored interest profiles (#138): staleness, rebuilds, races, retention."""

import io
import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from news.models import Story, StoryArticle
from opinions.models import Position
from reading.models import Bookmark, ReadingEvent
from recommendation import tasks
from recommendation.application import preferences, profiles
from recommendation.application.dismissals import dismiss_story, undo_dismissal
from recommendation.application.preferences import NoticeRequired, PersonalizationPaused
from recommendation.application.profiles import RebuildOutcome, load_profile, rebuild_profile
from recommendation.domain.areas import InterestArea
from recommendation.domain.preferences import PreferenceState
from recommendation.domain.profile_builder import ProfileEntries, StoryEntry
from recommendation.domain.profiles import ProfileEntryKind as Kind
from recommendation.models import (
    InterestProfile,
    InterestProfileEntry,
    RecommendationPreference,
    StoryDismissal,
)
from tests.recommendation.test_controls import while_locked
from tests.recommendation.test_ranking_signals import make_event, story_with

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
PAUSED = PreferenceState.PAUSED
ACTIVE = PreferenceState.ACTIVE


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    state = {"now": NOW}
    monkeypatch.setattr("django.utils.timezone.now", lambda: state["now"])
    return state


def make_reader(name="reader", *, areas=()):
    user = get_user_model().objects.create_user(username=name)
    preferences.update_preferences(user.pk, areas=areas, acknowledge_notice=True)
    return user


@pytest.fixture
def reader():
    return make_reader(areas=[InterestArea.HEALTH])


def preference(user):
    return RecommendationPreference.objects.get(user=user)


def load(user):
    return load_profile(preference(user))


def save(user, story, at=None):
    bookmark = Bookmark.objects.create(user=user, story=story)
    if at is not None:
        Bookmark.objects.filter(pk=bookmark.pk).update(created_at=at)
    return bookmark


def join(user, story, at=NOW, value="SUPPORT"):
    return Position.objects.create(
        user=user, story=story, value=value, state="ACTIVE", declared_at=at, changed_at=at
    )


def stories(entries):
    return {(item.kind.value, item.story_id): item.base_weight for item in entries.stories}


def stored_rows():
    return (
        list(InterestProfile.objects.order_by("pk").values()),
        list(InterestProfileEntry.objects.order_by("pk").values()),
    )


def sweep(limit=100, seconds=60):
    return profiles.rebuild_profiles(limit=limit, seconds=seconds)


# --- building and loading ------------------------------------------------------------


def test_a_profile_holds_the_areas_and_every_kind_of_signal(reader):
    saved, discussed, opened, read, sourced = (story_with() for _ in range(5))
    save(reader, saved)
    join(reader, discussed)
    make_event(reader, opened, at=NOW)
    make_event(reader, read, kind="STORY_READ", bucket="FROM_30_TO_120S", at=NOW)
    article = StoryArticle.objects.get(story=sourced).article
    make_event(reader, sourced, kind="SOURCE_OPENED", article=article, at=NOW)
    save(make_reader("other"), opened)

    built = load(reader)
    assert not built.stored
    assert built.entries.areas == (InterestArea.HEALTH,)
    assert stories(built.entries) == {
        ("SAVED", saved.pk): 1.0,
        ("DISCUSSED", discussed.pk): 1.0,
        ("READ", opened.pk): 0.35,
        ("READ", read.pk): 0.7,
        ("READ", sourced.pk): 0.7,
    }
    assert rebuild_profile(reader.pk) == RebuildOutcome.REBUILT
    assert load(reader) == profiles.Profile(built.entries, stored=True)


@pytest.mark.parametrize(
    ("bucket", "weight"),
    [("UNDER_10S", 0.35), ("FROM_10_TO_30S", 0.35), ("FROM_30_TO_120S", 0.7), ("OVER_120S", 0.7)],
)
def test_only_reads_over_thirty_seconds_are_long(reader, bucket, weight):
    story = story_with()
    make_event(reader, story, kind="STORY_READ", bucket=bucket, at=NOW)
    assert stories(load(reader).entries) == {("READ", story.pk): weight}
    assert profiles.LONG_READS < set(ReadingEvent.DurationBucket.values)


def test_an_older_long_read_is_not_lost_behind_many_recent_opens(reader):
    long_read = story_with()
    make_event(
        reader, long_read, kind="STORY_READ", bucket="OVER_120S", at=NOW - timedelta(days=20)
    )
    for _ in range(51):
        make_event(reader, story_with(), at=NOW)
    entries = load(reader).entries
    assert len(entries.stories) == 50
    assert ("READ", long_read.pk) in stories(entries)


def test_loading_writes_nothing_even_when_the_profile_is_stale(reader):
    rebuild_profile(reader.pk)
    before = stored_rows()
    save(reader, story_with())
    assert not load(reader).stored
    assert stored_rows() == before


def test_a_new_builder_version_makes_the_profile_stale(reader, settings):
    rebuild_profile(reader.pk)
    assert load(reader).stored
    settings.RECOMMENDATION_SIGNAL_WINDOW_DAYS = 60
    assert not load(reader).stored


def test_loading_costs_a_fixed_number_of_statements(reader):
    def statements():
        chosen = preference(reader)
        with CaptureQueriesContext(connection) as captured:
            loaded = load_profile(chosen)
        return loaded.stored, len(captured)

    def add(count):
        for _ in range(count):
            story = story_with()
            save(reader, story)
            join(reader, story)
            make_event(reader, story, at=NOW)

    add(1)
    assert statements() == (False, 8)
    rebuild_profile(reader.pk)
    assert statements() == (True, 6)
    add(30)
    assert statements() == (False, 8)
    rebuild_profile(reader.pk)
    assert statements() == (True, 6)


# --- undoing and expiry --------------------------------------------------------------


@pytest.mark.parametrize("stored", [False, True])
def test_an_undone_signal_counts_as_if_it_had_never_existed(reader, stored):
    kept, gone = story_with(), story_with()
    save(reader, kept)
    before = load(reader).entries

    def check(add, undo, changes=True):
        add()
        if stored:
            rebuild_profile(reader.pk)
        assert (load(reader).entries != before) is changes
        undo()
        assert load(reader).entries == before

    check(lambda: save(reader, gone), lambda: Bookmark.objects.filter(story=gone).delete())
    check(
        lambda: join(reader, gone),
        lambda: Position.objects.filter(user=reader).update(state="WITHDRAWN"),
    )
    # A dismissal is read by ranking itself and never becomes an entry.
    check(
        lambda: dismiss_story(user_id=reader.pk, story_id=gone.pk),
        lambda: undo_dismissal(user_id=reader.pk, story_id=gone.pk),
        changes=False,
    )
    areas = [InterestArea.HEALTH, InterestArea.TECHNOLOGY]
    check(
        lambda: preferences.update_preferences(reader.pk, areas=areas),
        lambda: preferences.update_preferences(reader.pk, areas=[InterestArea.HEALTH]),
    )


def test_a_changed_position_value_leaves_the_signature_alone(reader):
    position = join(reader, story_with())
    rebuild_profile(reader.pk)
    Position.objects.filter(pk=position.pk).update(value="OPPOSE", changed_at=NOW)
    assert load(reader).stored
    # Withdrawing and declaring again is a new declaration.
    Position.objects.filter(pk=position.pk).update(declared_at=NOW + timedelta(seconds=1))
    assert not load(reader).stored


def test_a_late_event_that_arrives_as_another_expires_changes_the_signature(reader, clock):
    """The count and the latest time stay equal, so they could not tell."""

    expiring, latest, late = (story_with() for _ in range(3))
    make_event(reader, expiring, at=NOW - timedelta(days=30) + timedelta(minutes=1))
    make_event(reader, latest, at=NOW)
    rebuild_profile(reader.pk)
    clock["now"] = NOW + timedelta(minutes=2)
    make_event(reader, late, at=NOW - timedelta(hours=1))
    loaded = load(reader)
    assert not loaded.stored
    assert set(stories(loaded.entries)) == {("READ", latest.pk), ("READ", late.pk)}


def test_signals_stop_counting_at_the_end_of_their_window(reader, clock):
    story = story_with()
    save(reader, story, at=NOW - timedelta(days=90))
    join(reader, story, at=NOW - timedelta(days=90))
    make_event(reader, story, at=NOW - timedelta(days=30))
    rebuild_profile(reader.pk)
    assert len(load(reader).entries.stories) == 3
    clock["now"] = NOW + timedelta(seconds=1)
    assert load(reader) == profiles.Profile(
        ProfileEntries(areas=(InterestArea.HEALTH,)), stored=False
    )


def test_after_a_reset_older_signals_never_count(reader, clock):
    story = story_with()
    save(reader, story, at=NOW)
    join(reader, story)
    rebuild_profile(reader.pk)
    clock["now"] = NOW + timedelta(minutes=1)
    preferences.reset_recommendation(reader.pk)
    # An event from before the reset that is delivered after it.
    make_event(reader, story, at=NOW)
    assert load(reader).entries == ProfileEntries()
    assert rebuild_profile(reader.pk) == RebuildOutcome.REBUILT
    assert not InterestProfileEntry.objects.exists()


# --- pause and notice ----------------------------------------------------------------


def test_a_refused_account_is_neither_read_nor_rebuilt(reader, settings):
    save(reader, story_with())
    rebuild_profile(reader.pk)
    before = stored_rows()

    def refused(error):
        chosen = preference(reader)
        with CaptureQueriesContext(connection) as captured, pytest.raises(error):
            load_profile(chosen)
        assert len(captured) == 0
        assert rebuild_profile(reader.pk) == RebuildOutcome.INACTIVE
        assert sweep().outcomes == {}
        assert stored_rows() == before

    preferences.update_preferences(reader.pk, state=PAUSED)
    refused(PersonalizationPaused)
    preferences.update_preferences(reader.pk, state=ACTIVE)
    settings.RECOMMENDATION_NOTICE_VERSION = 2
    refused(NoticeRequired)
    settings.RECOMMENDATION_NOTICE_VERSION = 1
    assert load(reader).stored


def test_an_account_without_a_row_gets_no_profile():
    user = get_user_model().objects.create_user(username="new")
    assert rebuild_profile(user.pk) == RebuildOutcome.INACTIVE
    assert not InterestProfile.objects.exists()
    assert not RecommendationPreference.objects.exists()


# --- races ---------------------------------------------------------------------------


@pytest.mark.parametrize("had_profile", [False, True])
@pytest.mark.parametrize(
    ("change", "outcome"),
    [
        (lambda user: preferences.reset_recommendation(user.pk), RebuildOutcome.SUPERSEDED),
        (
            lambda user: preferences.update_preferences(user.pk, state=PAUSED),
            RebuildOutcome.INACTIVE,
        ),
        (lambda user: Bookmark.objects.filter(user=user).delete(), RebuildOutcome.SUPERSEDED),
        (lambda user: user.delete(), RebuildOutcome.INACTIVE),
    ],
    ids=["reset", "pause", "bookmark", "account"],
)
def test_a_change_during_a_rebuild_wins(reader, monkeypatch, change, outcome, had_profile):
    save(reader, story_with())
    if had_profile:
        rebuild_profile(reader.pk)
    after = []

    def change_now():
        change(reader)
        after.append(stored_rows())

    monkeypatch.setattr(profiles, "_before_storing", change_now)
    assert rebuild_profile(reader.pk) == outcome
    assert [stored_rows()] == after


def test_a_rebuild_waits_for_a_control_in_flight(reader):
    save(reader, story_with())
    outcome = while_locked(
        reader,
        lambda: rebuild_profile(reader.pk),
        lambda: preferences.reset_recommendation(reader.pk),
    )
    assert outcome == RebuildOutcome.SUPERSEDED
    assert not InterestProfile.objects.exists()


def test_a_rebuild_refuses_to_run_inside_a_transaction(reader):
    with transaction.atomic(), pytest.raises(RuntimeError):
        rebuild_profile(reader.pk)


# --- sweep ---------------------------------------------------------------------------


def test_the_sweep_is_idempotent_and_equals_a_rebuild_from_nothing(reader, clock):
    save(reader, story_with())
    make_event(reader, story_with(), at=NOW)
    assert sweep().outcomes == {RebuildOutcome.REBUILT: 1}
    (first,), entries = stored_rows()
    clock["now"] = NOW + timedelta(hours=1)
    assert sweep().outcomes == {RebuildOutcome.UNCHANGED: 1}
    (second,), same_entries = stored_rows()
    assert same_entries == entries
    assert second == first | {"computed_at": clock["now"]}

    before = load(reader)
    InterestProfile.objects.all().delete()
    sweep()
    assert load(reader) == before


def test_the_sweep_repairs_entries_that_do_not_match_the_signals(reader):
    save(reader, story_with())
    rebuild_profile(reader.pk)
    expected = load(reader)
    InterestProfileEntry.objects.filter(kind="SAVED").delete()
    assert sweep().outcomes == {RebuildOutcome.REBUILT: 1}
    assert load(reader) == expected


def test_bounded_sweeps_reach_every_account_before_repeating_one(clock):
    users = [make_reader(f"reader-{number}") for number in range(5)]

    def built():
        rows = InterestProfile.objects.filter(computed_at=clock["now"])
        return set(rows.values_list("user_id", flat=True))

    seen = []
    for hour in range(3):
        clock["now"] = NOW + timedelta(hours=hour)
        sweep(limit=2)
        seen += sorted(built())
    assert len(seen) == 6 and set(seen) == {user.pk for user in users}


def test_after_a_daily_sweep_no_entry_rests_on_an_expired_event(reader, clock):
    old, recent = story_with(), story_with()
    make_event(reader, old, at=NOW - timedelta(days=29, hours=12))
    make_event(reader, recent, at=NOW)
    sweep()
    clock["now"] = NOW + timedelta(days=1)
    sweep()
    assert list(InterestProfileEntry.objects.filter(kind="READ").values_list("story_id")) == [
        (recent.pk,)
    ]


def test_one_failure_does_not_stop_the_sweep_and_is_logged_without_content(monkeypatch):
    broken, healthy = make_reader("broken"), make_reader("healthy")
    rebuild = profiles.rebuild_profile

    def fail_once(user_id):
        if user_id == broken.pk:
            raise RuntimeError("story 987654321 of broken")
        return rebuild(user_id)

    monkeypatch.setattr(profiles, "rebuild_profile", fail_once)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    pulso = logging.getLogger("pulso")
    handler.setFormatter(next(h.formatter for h in pulso.handlers if h.formatter))
    pulso.addHandler(handler)
    try:
        result = sweep()
    finally:
        pulso.removeHandler(handler)
    assert (result.failed, result.outcomes, result.overdue) == (1, {RebuildOutcome.REBUILT: 1}, 1)
    assert InterestProfile.objects.get().user_id == healthy.pk
    failure, summary = (json.loads(line) for line in stream.getvalue().splitlines())
    assert failure["exception_class"] == "RuntimeError"
    assert (summary["outcome"], summary["rebuilt_count"], summary["failed_count"]) == (
        "partial",
        1,
        1,
    )
    assert "987654321" not in stream.getvalue()
    assert not {"user_id", "story_id", "areas"} & (set(failure) | set(summary))


def test_the_time_budget_ends_a_sweep(reader):
    assert sweep(seconds=0).outcomes == {}


# --- retention -----------------------------------------------------------------------


def test_retention_deletes_only_what_nobody_may_use(clock, settings):
    story = story_with()
    users = {name: make_reader(name) for name in ("active", "paused", "resumed", "unseen")}
    for user in users.values():
        save(user, story)
        rebuild_profile(user.pk)
        dismiss_story(user_id=user.pk, story_id=story.pk)
    preferences.update_preferences(users["paused"].pk, state=PAUSED)
    preferences.update_preferences(users["resumed"].pk, state=PAUSED)

    def left(model):
        return set(model.objects.values_list("user__username", flat=True))

    clock["now"] = NOW + timedelta(days=30)
    preferences.update_preferences(users["resumed"].pk, state=ACTIVE)
    # The reader of "unseen" never saw a newer notice, so nothing rebuilds the profile.
    RecommendationPreference.objects.filter(user=users["unseen"]).update(notice_version=9)
    sweep()
    assert profiles.prune_expired() == {"profiles": 0, "dismissals": 0}

    clock["now"] += timedelta(seconds=1)
    assert profiles.prune_expired() == {"profiles": 2, "dismissals": 0}
    assert left(InterestProfile) == {"active", "resumed"}
    assert set(InterestProfileEntry.objects.values_list("profile__user__username", flat=True)) == {
        "active",
        "resumed",
    }

    dismiss_story(user_id=users["active"].pk, story_id=story_with().pk)
    clock["now"] = NOW + timedelta(days=90, seconds=1)
    sweep()
    assert profiles.prune_expired() == {"profiles": 0, "dismissals": 4}
    assert left(StoryDismissal) == {"active"}
    assert profiles.prune_expired() == {"profiles": 0, "dismissals": 0}


def test_a_long_backlog_is_deleted_in_batches(clock, monkeypatch):
    monkeypatch.setattr(profiles, "PRUNE_BATCH_SIZE", 2)
    monkeypatch.setattr(profiles, "PRUNE_MAX_BATCHES", 2)
    user = make_reader()
    for _ in range(5):
        dismiss_story(user_id=user.pk, story_id=story_with().pk)
    clock["now"] = NOW + timedelta(days=91)
    assert [profiles.prune_expired()["dismissals"] for _ in range(3)] == [4, 1, 0]


# --- tasks ---------------------------------------------------------------------------


def test_the_tasks_report_counts_only(reader):
    assert tasks.rebuild_profiles.apply().get() == {"rebuilt": 1, "failed": 0, "overdue": 0}
    assert tasks.rebuild_profiles.apply().get() == {"unchanged": 1, "failed": 0, "overdue": 0}
    assert tasks.prune_expired.apply().get() == {"profiles": 0, "dismissals": 0}


def test_deleting_a_story_only_makes_the_profile_stale(reader):
    story = story_with()
    make_event(reader, story, at=NOW)
    rebuild_profile(reader.pk)
    Story.objects.filter(pk=story.pk).delete()
    assert not load(reader).stored
    assert load(reader).entries.stories == ()


def test_the_entry_type_matches_the_stored_row(reader):
    story = story_with()
    save(reader, story, at=NOW - timedelta(days=3))
    rebuild_profile(reader.pk)
    assert load(reader).entries.stories == (
        StoryEntry(Kind.SAVED, story.pk, 1.0, NOW - timedelta(days=3)),
    )
