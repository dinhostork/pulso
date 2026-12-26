"""Feed composition and viewer decoration over user-independent News reads (#47).

News decides every factual field without knowing the account. Reading adds
only `viewer.bookmarked`, with one batched lookup after the factual snapshot,
so two accounts reading the same state receive identical facts.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from news.application.story_read import (
    DEFAULT_PAGE_SIZE,
    Page,
    StoryCardDTO,
    StoryDetailDTO,
    feed_candidates,
    ordered_cards,
    story_detail,
)
from reading.application.bookmarks import bookmarked_story_ids


@dataclass(frozen=True)
class ViewerFeedPage:
    page: Page[StoryCardDTO]
    bookmarked: frozenset[int]


@dataclass(frozen=True)
class ViewerOrderedCards:
    cards: tuple[StoryCardDTO, ...]
    bookmarked: frozenset[int]
    remaining: tuple[int, ...]


@dataclass(frozen=True)
class ViewerStoryDetail:
    detail: StoryDetailDTO
    bookmarked: bool


def feed_for_viewer(
    *, user, cursor: str | None = None, limit: int = DEFAULT_PAGE_SIZE
) -> ViewerFeedPage:
    """The shared factual feed order (no personalization) plus this account's bookmarks."""

    page = feed_candidates(cursor=cursor, limit=limit)
    ids = tuple(int(card.id) for card in page.results)
    return ViewerFeedPage(
        page, bookmarked_story_ids(user=user, story_ids=ids) if ids else frozenset()
    )


def ordered_cards_for_viewer(*, user, story_ids: Sequence[int], limit: int) -> ViewerOrderedCards:
    """The next page of an order Recommendation froze, with the facts and viewer state of Latest."""

    page = ordered_cards(story_ids, limit=limit)
    ids = tuple(int(card.id) for card in page.cards)
    return ViewerOrderedCards(
        page.cards, bookmarked_story_ids(user=user, story_ids=ids), page.remaining
    )


def story_detail_for_viewer(*, user, story_id: int) -> ViewerStoryDetail:
    detail = story_detail(story_id)
    pk = int(detail.id)
    return ViewerStoryDetail(detail, pk in bookmarked_story_ids(user=user, story_ids=(pk,)))
