"""Provider selection, pinned identities and the News compatibility surface."""

import sys

import pytest

import news.adapters.local_embeddings as legacy_local
from news.application import registry
from semantic import local_embeddings
from semantic.deterministic_embeddings import DeterministicEmbeddingProvider
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.ports import EmbeddingError, EmbeddingErrorKind
from semantic.providers import PROVIDER_NAMES, UnknownEmbeddingProvider, embedding_provider_for


def test_names_select_fresh_providers():
    assert PROVIDER_NAMES == ("deterministic", "local")
    assert isinstance(embedding_provider_for("deterministic"), DeterministicEmbeddingProvider)
    first, second = embedding_provider_for("local"), embedding_provider_for("local")
    assert isinstance(first, LocalEmbeddingProvider) and first is not second


def test_unknown_name_is_refused():
    with pytest.raises(UnknownEmbeddingProvider):
        embedding_provider_for("hosted")


def test_model_keys_are_unchanged_so_stored_vectors_stay_comparable():
    assert LocalEmbeddingProvider.identity.model_key == (
        "fastembed:BAAI/bge-small-en-v1.5@52398278842e"
    )
    assert LocalEmbeddingProvider.identity.dimension == 384
    assert DeterministicEmbeddingProvider.identity.model_key == "deterministic:sha256-token-hash@1"
    assert DeterministicEmbeddingProvider.identity.dimension == 64


def test_news_registry_and_legacy_module_delegate_to_semantic():
    assert registry.embedding_provider_for is embedding_provider_for
    assert registry.UnknownEmbeddingProvider is UnknownEmbeddingProvider
    assert legacy_local.LocalEmbeddingProvider is LocalEmbeddingProvider
    assert legacy_local.download is local_embeddings.download


def test_local_provider_without_the_optional_group_fails_permanently(monkeypatch):
    monkeypatch.setitem(sys.modules, "fastembed", None)

    with pytest.raises(EmbeddingError) as raised:
        LocalEmbeddingProvider().embed(["text"])

    assert raised.value.kind == EmbeddingErrorKind.PROVIDER_FAILED
    assert raised.value.retryable is False
