"""Provider-agnostic embedding calls and vector checks.

Callers pass their own bounds: each text is at most `max_chars` code points and
each provider call receives at most `max_batch` texts. Every returned vector is
checked against the provider's identity (count, length, finiteness) and never
truncated or padded. Provider exceptions are translated into `EmbeddingError`
without keeping their text, which may contain inputs.
"""

import base64
import math
import struct
from collections.abc import Sequence

from semantic.ports import (
    EmbeddingDimensionError,
    EmbeddingError,
    EmbeddingErrorKind,
    EmbeddingModel,
    EmbeddingProvider,
    Vector,
)


def encode_vector(vector: Sequence[float]) -> str:
    """The recorded form of a vector: little-endian float32 values in base64."""

    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode("ascii")


def decode_vector(encoded: str) -> Vector:
    data = base64.b64decode(encoded)
    return tuple(struct.unpack(f"<{len(data) // 4}f", data))


def checked_vector(vector: Sequence[float], identity: EmbeddingModel) -> Vector:
    """One finite vector of exactly the identity's dimension, as floats."""

    if len(vector) != identity.dimension:
        raise EmbeddingDimensionError(identity.dimension, len(vector), model_key=identity.model_key)
    try:
        values = tuple(float(value) for value in vector)
    except TypeError, ValueError:
        values = ()
    if len(values) != identity.dimension or not all(math.isfinite(value) for value in values):
        raise EmbeddingError(
            EmbeddingErrorKind.INVALID_OUTPUT,
            "Embedding provider returned a non-numeric or non-finite value.",
            model_key=identity.model_key,
        )
    return values


def embed_texts(
    provider: EmbeddingProvider,
    texts: Sequence[str],
    *,
    max_chars: int,
    max_batch: int,
) -> tuple[Vector, ...]:
    """Embed bounded texts in bounded batches; one checked vector per text, in order."""

    identity = provider.identity
    for text in texts:
        if not isinstance(text, str) or not text.strip():
            raise EmbeddingError(
                EmbeddingErrorKind.INVALID_INPUT,
                "Embedding input must be nonempty text.",
                model_key=identity.model_key,
            )
        if len(text) > max_chars:
            raise EmbeddingError(
                EmbeddingErrorKind.INVALID_INPUT,
                f"Embedding input exceeds {max_chars} characters.",
                model_key=identity.model_key,
            )
    vectors: list[Vector] = []
    for start in range(0, len(texts), max_batch):
        batch = list(texts[start : start + max_batch])
        try:
            returned = provider.embed(batch)
        except EmbeddingError:
            raise
        except TimeoutError, ConnectionError:
            raise EmbeddingError(
                EmbeddingErrorKind.PROVIDER_UNAVAILABLE,
                "Embedding provider is temporarily unavailable.",
                model_key=identity.model_key,
                retryable=True,
            ) from None
        except Exception:
            # Third-party errors may carry inputs or payloads; keep none of it.
            raise EmbeddingError(
                EmbeddingErrorKind.PROVIDER_FAILED,
                "Embedding provider failed.",
                model_key=identity.model_key,
            ) from None
        if len(returned) != len(batch):
            raise EmbeddingError(
                EmbeddingErrorKind.INVALID_OUTPUT,
                f"Embedding provider returned {len(returned)} vectors for {len(batch)} inputs.",
                model_key=identity.model_key,
            )
        vectors.extend(checked_vector(vector, identity) for vector in returned)
    return tuple(vectors)
