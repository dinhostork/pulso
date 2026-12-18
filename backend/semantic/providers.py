"""Embedding-provider selection by configured name."""

from semantic.deterministic_embeddings import DeterministicEmbeddingProvider
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.ports import EmbeddingProvider


class UnknownEmbeddingProvider(ValueError):
    """No embedding provider has the configured name."""


PROVIDER_NAMES = ("deterministic", "local")


def embedding_provider_for(name: str) -> EmbeddingProvider:
    """A new provider for `name`: `deterministic` (tests) or `local` (fastembed)."""

    if name == "deterministic":
        return DeterministicEmbeddingProvider()
    if name == "local":
        return LocalEmbeddingProvider()
    raise UnknownEmbeddingProvider(f"Unknown embedding provider: {name}")
