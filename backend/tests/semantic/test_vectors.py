"""The provider-agnostic embedding calls take explicit bounds and keep no provider text."""

import math

import pytest

from semantic.deterministic_embeddings import DeterministicEmbeddingProvider
from semantic.ports import EmbeddingDimensionError, EmbeddingError, EmbeddingErrorKind
from semantic.vectors import checked_vector, embed_texts

SECRET = "SENTINEL_INPUT_TEXT"


class RecordingProvider(DeterministicEmbeddingProvider):
    def __init__(self):
        self.batches = []

    def embed(self, texts):
        self.batches.append(list(texts))
        return super().embed(texts)


class RaisingProvider(DeterministicEmbeddingProvider):
    def __init__(self, error):
        self.error = error

    def embed(self, texts):
        raise self.error


def test_batches_follow_the_callers_bound_and_keep_input_order():
    provider = RecordingProvider()
    texts = [f"text number {index}" for index in range(7)]

    vectors = embed_texts(provider, texts, max_chars=50, max_batch=3)

    assert [len(batch) for batch in provider.batches] == [3, 3, 1]
    assert vectors == DeterministicEmbeddingProvider().embed(texts)


@pytest.mark.parametrize("text", ["", "   ", "x" * 11])
def test_blank_or_oversized_input_is_refused_before_any_provider_call(text):
    provider = RecordingProvider()

    with pytest.raises(EmbeddingError) as raised:
        embed_texts(provider, [text], max_chars=10, max_batch=4)

    assert raised.value.kind == EmbeddingErrorKind.INVALID_INPUT
    assert provider.batches == []


@pytest.mark.parametrize(
    ("error", "kind", "retryable"),
    [
        (TimeoutError(SECRET), EmbeddingErrorKind.PROVIDER_UNAVAILABLE, True),
        (ConnectionError(SECRET), EmbeddingErrorKind.PROVIDER_UNAVAILABLE, True),
        (RuntimeError(SECRET), EmbeddingErrorKind.PROVIDER_FAILED, False),
    ],
)
def test_provider_exceptions_become_safe_errors(error, kind, retryable):
    with pytest.raises(EmbeddingError) as raised:
        embed_texts(RaisingProvider(error), [SECRET], max_chars=100, max_batch=4)

    assert raised.value.kind == kind
    assert raised.value.retryable is retryable
    assert SECRET not in str(raised.value)
    assert raised.value.__cause__ is None


def test_vector_count_must_match_the_batch():
    class ShortProvider(DeterministicEmbeddingProvider):
        def embed(self, texts):
            return super().embed(texts)[:-1]

    with pytest.raises(EmbeddingError) as raised:
        embed_texts(ShortProvider(), ["a", "b"], max_chars=10, max_batch=4)

    assert raised.value.kind == EmbeddingErrorKind.INVALID_OUTPUT


def test_checked_vector_enforces_dimension_and_finiteness():
    identity = DeterministicEmbeddingProvider.identity
    good = (0.5,) * identity.dimension

    assert checked_vector(list(good), identity) == good
    with pytest.raises(EmbeddingDimensionError):
        checked_vector(good[:-1], identity)
    with pytest.raises(EmbeddingError) as raised:
        checked_vector((math.nan,) * identity.dimension, identity)
    assert raised.value.kind == EmbeddingErrorKind.INVALID_OUTPUT
