"""Opt-in check of the real local embedding model (not part of the default suite).

Requires the optional `embeddings` dependency group and a model downloaded by
the explicit step in backend/README.md. The session DNS guard stays active, so
this also proves the adapter embeds without any network access.
"""

import math

import pytest

pytestmark = pytest.mark.local_embedding


def _cosine(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def test_local_model_embeds_offline_with_its_declared_identity():
    pytest.importorskip("fastembed")
    from semantic.local_embeddings import LocalEmbeddingProvider
    from semantic.vectors import embed_texts as embed_bounded

    def embed_texts(provider, texts):
        return embed_bounded(provider, texts, max_chars=2000, max_batch=32)

    provider = LocalEmbeddingProvider()
    same_event, reworded, unrelated = embed_texts(
        provider,
        [
            "Storm damage forces the northern harbor to close for repairs.",
            "Port authorities shut the north harbour after the storm damaged its piers.",
            "A museum opens an exhibition of medieval maps this weekend.",
        ],
    )

    assert provider.identity.model_key.startswith("fastembed:BAAI/bge-small-en-v1.5@")
    assert len(same_event) == provider.identity.dimension == 384
    assert _cosine(same_event, reworded) > _cosine(same_event, unrelated)
    assert embed_texts(provider, ["Storm damage forces the northern harbor to close for repairs."])[
        0
    ] == pytest.approx(same_event, abs=1e-5)


def test_missing_weights_fail_permanently_without_downloading(tmp_path):
    pytest.importorskip("fastembed")
    from semantic.local_embeddings import LocalEmbeddingProvider
    from semantic.ports import EmbeddingError, EmbeddingErrorKind

    with pytest.raises(EmbeddingError) as raised:
        LocalEmbeddingProvider(cache_dir=str(tmp_path)).embed(["text"])

    assert raised.value.kind == EmbeddingErrorKind.PROVIDER_FAILED
    assert raised.value.retryable is False
    assert "not downloaded" in raised.value.message
    assert list(tmp_path.iterdir()) == []
