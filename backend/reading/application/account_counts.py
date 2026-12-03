"""Owner-scoped Reading counts for the Accounts deletion workflow."""

from dataclasses import dataclass

from reading.models import Bookmark, FeedImpression


@dataclass(frozen=True)
class AccountReadingCounts:
    bookmarks: int
    impressions: int


def account_reading_counts(user_id: int) -> AccountReadingCounts:
    return AccountReadingCounts(
        bookmarks=Bookmark.objects.filter(user_id=user_id).count(),
        impressions=FeedImpression.objects.filter(user_id=user_id).count(),
    )
