"""Explicit News adapter and embedding-provider selection by configured name.

Embedding providers are selected by `semantic.providers`, shared with the
Opinion Engine; the names are re-exported here for News callers.
"""

from news.adapters.jsonfeed import JsonFeedAdapter
from news.adapters.rss import RssAdapter
from news.application.ports import SourceAdapter
from semantic.providers import UnknownEmbeddingProvider, embedding_provider_for

__all__ = [
    "UnknownAdapterKind",
    "UnknownEmbeddingProvider",
    "adapter_for",
    "embedding_provider_for",
]


class UnknownAdapterKind(ValueError):
    """No source adapter handles the requested kind."""


def adapter_for(kind: str) -> SourceAdapter:
    """Return a fresh adapter without loading models or discovering plugins."""

    if kind == "RSS":
        return RssAdapter()
    if kind == "JSON_FEED":
        return JsonFeedAdapter()
    raise UnknownAdapterKind(f"Unknown source adapter kind: {kind}")
