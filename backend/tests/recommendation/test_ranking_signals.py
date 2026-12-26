"""The read-only interfaces Recommendation ranks from (#132)."""

import inspect
import uuid
from dataclasses import fields
from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from news.application import ranking_reads
from news.application.embeddings import configured_provider
from news.application.story_read import feed_candidates
from news.models import Source, Story, StoryEmbedding
from opinions.application import participation, ranking_signals
from opinions.models import Opinion, Position
from reading.application import ranking_signals as reading_signals
from reading.models import Bookmark, FeedImpression, ReadingEvent
from tests.news.story_read_builders import make_article, make_published_story

pytestmark = pytest.mark.django_db(transaction=True)

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=365)
MODEL = configured_provider().identity.model_key


@pytest.fixture
def reader():
    return get_user_model().objects.create_user(username="reader", display_name="Reader")


@pytest.fixture
def other():
    return get_user_model().objects.create_user(username="other")


def make_vector(story, value=1.0, model_key=MODEL):
    return StoryEmbedding.objects.create(
        story=story, model_key=model_key, dimension=2, vector=[value, 0.5], member_count=1
    )


def story_with(**changes):
    story, _ = make_published_story(make_article())
    Story.objects.filter(pk=story.pk).update(**changes)
    story.refresh_from_db()
    return story


# --- the exact surface ---------------------------------------------------------------


def test_the_interfaces_expose_exactly_the_documented_data():
    """A new parameter or field needs a decision (ADR-0008, ADR-0019)."""

    def names(cls):
        return tuple(field.name for field in fields(cls))

    account = ("user_id", "since", "limit")
    for function in (
        ranking_signals.participated_story_ids,
        reading_signals.saved_stories,
        reading_signals.reading_evidence,
        reading_signals.for_you_exposures,
    ):
        parameters = inspect.signature(function).parameters.values()
        assert tuple(item.name for item in parameters) == account
        assert all(item.kind is item.KEYWORD_ONLY for item in parameters)
        assert all(item.default is item.empty for item in parameters)
    for digest in (
        ranking_signals.participation_digest,
        reading_signals.saved_stories_digest,
        reading_signals.reading_evidence_digest,
    ):
        assert tuple(inspect.signature(digest).parameters) == ("user_id", "since")
    assert tuple(inspect.signature(ranking_reads.ranking_candidates).parameters) == ("limit",)
    assert names(ranking_signals.JoinedDiscussion) == ("story_id", "declared_at")
    assert names(reading_signals.SavedStory) == ("story_id", "saved_at")
    assert names(reading_signals.StoryExposure) == ("story_id", "sessions")
    assert names(reading_signals.ReadingEvidence) == (
        "story_id",
        "opened",
        "longest_read",
        "source_opened",
        "latest_at",
    )
    assert names(ranking_reads.RankingCandidate) == (
        "story_id",
        "created_at",
        "published_at",
        "source_ids",
        "vector",
    )


# --- News ----------------------------------------------------------------------------


def test_candidates_match_latest_and_leave_out_what_the_feed_leaves_out():
    kept = [story_with() for _ in range(4)]
    # Equal creation times fall back to the ID, as in Latest.
    Story.objects.filter(pk__in=[kept[0].pk, kept[1].pk]).update(created_at=NOW)
    story_with(status=Story.Status.ARCHIVED)
    story_with(refresh_state=Story.RefreshState.STALE)
    story_with(member_signature="b" * 64)
    make_published_story()
    latest = [int(card.id) for card in feed_candidates(limit=50).results]
    candidates = ranking_reads.ranking_candidates(limit=300)
    assert [item.story_id for item in candidates.stories] == latest
    assert set(latest) == {story.pk for story in kept}
    limited = ranking_reads.ranking_candidates(limit=2)
    assert [item.story_id for item in limited.stories] == latest[:2]


def test_a_candidate_carries_its_vector_sources_and_effective_publication_time(monkeypatch):
    monkeypatch.setattr("django.utils.timezone.now", lambda: NOW)
    source = Source.objects.create(slug="shared", name="Shared")
    articles = [make_article(source=source), make_article(source=source), make_article()]
    story, _ = make_published_story(*articles)
    make_vector(story, 0.25)
    make_vector(story, 0.75, model_key="another-model")
    created = NOW - timedelta(days=2)
    for published, expected in (
        (NOW - timedelta(hours=3), NOW - timedelta(hours=3)),
        (NOW + timedelta(hours=3), NOW),
        (None, created),
    ):
        Story.objects.filter(pk=story.pk).update(created_at=created, last_published_at=published)
        candidates = ranking_reads.ranking_candidates(limit=300)
        (candidate,) = candidates.stories
        assert candidate.published_at == expected
        assert candidate.created_at == created
    assert candidates.model_key == MODEL
    assert candidate.vector == [0.25, 0.5]
    assert candidate.source_ids == tuple(sorted({source.pk, articles[2].source_id}))


def test_a_story_without_a_vector_of_this_model_is_kept_with_none():
    story = story_with()
    make_vector(story, model_key="another-model")
    (candidate,) = ranking_reads.ranking_candidates(limit=300).stories
    assert (candidate.story_id, candidate.vector) == (story.pk, None)


def test_story_vectors_never_mix_models_or_return_archived_stories():
    active, archived, bare = story_with(), story_with(status=Story.Status.ARCHIVED), story_with()
    # A Story being refreshed keeps its last vector, so an old save still counts.
    stale = story_with(refresh_state=Story.RefreshState.STALE)
    for story in (active, archived, stale):
        make_vector(story)
    make_vector(active, 0.75, model_key="another-model")
    make_vector(bare, model_key="another-model")
    ids = [active.pk, archived.pk, bare.pk, stale.pk, 999_999]
    vectors = ranking_reads.story_vectors(ids, model_key=MODEL)
    assert set(vectors) == {active.pk, stale.pk}
    assert vectors[active.pk] == [1.0, 0.5]


# --- Reading -------------------------------------------------------------------------


def make_event(user, story, kind="STORY_OPENED", at=NOW, bucket=None, article=None, session=None):
    return ReadingEvent.objects.create(
        user=user,
        story=story,
        article=article,
        kind=kind,
        duration_bucket=bucket,
        event_id=uuid.uuid4(),
        reading_session_id=session or uuid.uuid4(),
        policy_version=1,
        occurred_at=at,
        received_at=NOW,
    )


def make_impression(user, story, *, surface="FOR_YOU_FEED", at=NOW):
    return FeedImpression.objects.create(
        user=user,
        story=story,
        original_story_id=story.pk,
        event_id=uuid.uuid4(),
        feed_session_id=uuid.uuid4(),
        position=0,
        surface=surface,
        policy_version=1,
        occurred_at=at,
        received_at=NOW,
    )


def test_saved_stories_are_bounded_and_latest_first(reader, other):
    stories = [story_with() for _ in range(3)]
    for days, story in enumerate(stories):
        Bookmark.objects.create(user=reader, story=story)
        Bookmark.objects.filter(story=story).update(created_at=NOW - timedelta(days=days))
    Bookmark.objects.create(user=other, story=stories[2])
    since = NOW - timedelta(days=1)
    saved = reading_signals.saved_stories(user_id=reader.pk, since=since, limit=50)
    assert [(item.story_id, item.saved_at) for item in saved] == [
        (stories[0].pk, NOW),
        (stories[1].pk, since),
    ]
    assert reading_signals.saved_stories(user_id=reader.pk, since=LONG_AGO, limit=1) == saved[:1]


def test_reading_evidence_joins_every_session_of_a_story(reader, other):
    article = make_article()
    story, _ = make_published_story(article)
    only_source, opened, expired = story_with(), story_with(), story_with()
    session, hour = uuid.uuid4(), timedelta(hours=1)
    make_event(reader, story, at=NOW - 3 * hour, session=session)
    make_event(reader, story, "STORY_READ", NOW - 2 * hour, "FROM_30_TO_120S", session=session)
    # A later, shorter read never lowers the evidence.
    make_event(reader, story, "STORY_READ", NOW - hour, "UNDER_10S")
    make_event(reader, story, "STORY_READ", NOW - hour, "FROM_10_TO_30S")
    make_event(reader, only_source, "SOURCE_OPENED", NOW - 4 * hour, article=article)
    make_event(reader, opened, at=NOW - 5 * hour)
    make_event(reader, expired, at=NOW - 31 * 24 * hour)
    make_event(other, opened, "STORY_READ", NOW, "OVER_120S")

    Evidence = reading_signals.ReadingEvidence
    since = NOW - timedelta(days=30)
    evidence = reading_signals.reading_evidence(user_id=reader.pk, since=since, limit=50)
    assert evidence == (
        Evidence(story.pk, True, "FROM_30_TO_120S", False, NOW - hour),
        Evidence(only_source.pk, False, None, True, NOW - 4 * hour),
        Evidence(opened.pk, True, None, False, NOW - 5 * hour),
    )
    assert reading_signals.reading_evidence(user_id=reader.pk, since=since, limit=1) == evidence[:1]


def test_exposures_count_for_you_sessions_only(reader, other):
    often, once, latest_only, removed = (story_with() for _ in range(4))
    for hours in (1, 2, 3):
        make_impression(reader, often, at=NOW - timedelta(hours=hours))
        make_impression(reader, latest_only, surface="HOME_FEED")
    make_impression(reader, once)
    # Reported late, from before the reset.
    make_impression(reader, once, at=NOW - timedelta(days=2))
    make_impression(reader, removed)
    make_impression(other, once)
    removed.delete()
    since = NOW - timedelta(days=1)
    exposures = reading_signals.for_you_exposures(user_id=reader.pk, since=since, limit=300)
    assert [(item.story_id, item.sessions) for item in exposures] == [(often.pk, 3), (once.pk, 1)]


# --- Opinions ------------------------------------------------------------------------


def joined(user, since=LONG_AGO, limit=50):
    return ranking_signals.participated_story_ids(user_id=user.pk, since=since, limit=limit)


def test_editing_a_position_changes_nothing_and_leaving_removes_it(reader, other):
    story = story_with()
    opinion, _ = participation.publish_opinion(
        author_id=reader.pk,
        story_id=story.pk,
        client_request_id=uuid.uuid4(),
        value="SUPPORT",
        body="Shelters help.",
    )
    before = joined(reader)
    assert [item.story_id for item in before] == [story.pk]
    assert joined(other) == ()
    participation.edit_opinion(
        opinion_id=opinion.pk,
        author_id=reader.pk,
        value="OPPOSE",
        body="They do not.",
        expected_revision=1,
    )
    position = Position.objects.get()
    assert (position.value, position.changed_at > position.declared_at) == ("OPPOSE", True)
    assert joined(reader) == before
    participation.delete_opinion(opinion_id=opinion.pk, author_id=reader.pk)
    assert Opinion.objects.exists() and joined(reader) == ()


def test_only_active_positions_in_the_window_count(reader):
    expected = []
    for days, state in enumerate(("ACTIVE", "ACTIVE", "SUSPENDED", "WITHDRAWN", "ACTIVE")):
        story, declared = story_with(), NOW - timedelta(days=days)
        Position.objects.create(
            user=reader,
            story=story,
            value="SUPPORT",
            state=state,
            declared_at=declared,
            changed_at=NOW,
        )
        expected.append((story.pk, declared))
    items = joined(reader, since=NOW - timedelta(days=3))
    assert [(item.story_id, item.declared_at) for item in items] == expected[:2]
    assert joined(reader, limit=1) == items[:1]


# --- cost ----------------------------------------------------------------------------


def test_the_number_of_statements_does_not_grow(reader):
    def statements():
        counts = []
        for read in (
            lambda: ranking_reads.ranking_candidates(limit=300),
            lambda: ranking_reads.story_vectors(ids, model_key=MODEL),
            lambda: reading_signals.saved_stories(user_id=reader.pk, since=LONG_AGO, limit=50),
            lambda: reading_signals.reading_evidence(user_id=reader.pk, since=LONG_AGO, limit=50),
            lambda: reading_signals.for_you_exposures(user_id=reader.pk, since=LONG_AGO, limit=300),
            lambda: joined(reader),
            lambda: reading_signals.saved_stories_digest(user_id=reader.pk, since=LONG_AGO),
            lambda: reading_signals.reading_evidence_digest(user_id=reader.pk, since=LONG_AGO),
            lambda: ranking_signals.participation_digest(user_id=reader.pk, since=LONG_AGO),
        ):
            with CaptureQueriesContext(connection) as captured:
                assert read()
            counts.append(len(captured))
        return counts

    def add(count):
        for _ in range(count):
            story = story_with()
            ids.append(story.pk)
            make_vector(story)
            Bookmark.objects.create(user=reader, story=story)
            make_event(reader, story)
            make_impression(reader, story)
            Position.objects.create(
                user=reader,
                story=story,
                value="SUPPORT",
                state="ACTIVE",
                declared_at=NOW,
                changed_at=NOW,
            )

    ids: list[int] = []
    add(1)
    # The candidates count their transaction: BEGIN, its isolation level and COMMIT.
    assert statements() == [6, 1, 1, 1, 1, 1, 1, 1, 1]
    add(30)
    assert statements() == [6, 1, 1, 1, 1, 1, 1, 1, 1]
