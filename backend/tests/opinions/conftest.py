from datetime import UTC, datetime

import pytest

from news.models import (
    Article,
    RawArticle,
    Source,
    SourceEndpoint,
    Story,
    StoryArticle,
)

NOW = datetime(2026, 9, 19, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def offline_dns(monkeypatch):
    monkeypatch.setattr("news.adapters.targets._resolve", lambda *_: ("8.8.8.8",))


@pytest.fixture
def make_story():
    def factory(number: int, *, status=Story.Status.ACTIVE) -> tuple[Story, Article]:
        source = Source.objects.create(slug=f"reading-source-{number}", name=f"Source {number}")
        endpoint = SourceEndpoint.objects.create(
            source=source,
            kind=SourceEndpoint.Kind.RSS,
            url=f"https://reading-feed-{number}.example.org/rss",
        )
        raw = RawArticle.objects.create(
            endpoint=endpoint,
            external_key_kind=RawArticle.ExternalKeyKind.EXTERNAL_ID,
            external_key=f"reading-{number}",
            external_id=f"reading-{number}",
            url=f"https://reading-news-{number}.example.org/item",
            payload={"title": f"Reading article {number}"},
            payload_hash=f"{number:064d}",
            fetched_at=NOW,
        )
        article = Article.objects.create(
            source=source,
            endpoint=endpoint,
            raw_article=raw,
            external_id=f"reading-{number}",
            canonical_url=f"https://reading-news-{number}.example.org/item",
            title=f"Reading article {number}",
            body_text="Source-grounded body.",
            language="en",
            content_fingerprint=f"{number:064d}",
            first_seen_at=NOW,
        )
        story = Story.objects.create(language="en", status=status)
        StoryArticle.objects.create(
            story=story,
            article=article,
            method=StoryArticle.Method.MANUAL,
            is_primary=True,
        )
        return story, article

    return factory


@pytest.fixture
def engine_integrity(transactional_db):
    """Fail a test of the real engine that leaves derived rows inconsistent (#97)."""

    from opinions.application.integrity import engine_errors

    yield
    assert not any(engine_errors().values()), engine_errors()
