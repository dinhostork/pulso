"""Replay recorded local-model vectors for the Story evaluation corpus, offline.

The in-repository deterministic double (`semantic.deterministic_embeddings`)
hashes words, so it cannot tell a reworded report of one event from a
templated report of another; the #26 corpus is built to expose exactly that.
Matching quality is therefore measured with the real local model's vectors.

`recorded_local_embeddings.json` holds those vectors: one per corpus input
text, keyed by the SHA-256 of the exact text `embed_articles` sends, in the
format of `tests.semantic.recorded`. They were produced by
`semantic.local_embeddings.LocalEmbeddingProvider` at its pinned revision.
`RecordedEmbeddingProvider` has the same identity, so rows it writes carry the
real `model_key`. It needs no model, no network and no optional dependency.
Any text that was not recorded fails instead of inventing a vector.

Re-record after changing the corpus text, the input rule or the pinned model:

    uv run --locked --group embeddings python -m tests.news.recorded_embeddings

The opt-in `local_embedding` test checks that the recording still matches the
live model.
"""

import json
from pathlib import Path

from semantic.local_embeddings import LocalEmbeddingProvider
from tests.semantic import recorded
from tests.semantic.recorded import decode, text_key

RECORDING_PATH = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "news"
    / "stories"
    / "recorded_local_embeddings.json"
)

__all__ = [
    "RECORDING_PATH",
    "RecordedEmbeddingProvider",
    "corpus_inputs",
    "decode",
    "record",
    "text_key",
]


class RecordedEmbeddingProvider(recorded.RecordedEmbeddingProvider):
    identity = LocalEmbeddingProvider.identity
    recording_path = RECORDING_PATH


def corpus_inputs() -> list[str]:
    """The exact input text `embed_articles` builds for every corpus Article."""

    from django.conf import settings

    from news.domain.embeddings import article_embedding_input
    from tests.news.story_corpus import read_corpus

    return [
        article_embedding_input(
            title=article.title,
            description="",
            body_text=article.body,
            max_chars=settings.NEWS_EMBEDDING_MAX_INPUT_CHARS,
        )
        for article in read_corpus().articles
    ]


def record() -> dict:
    """Embed every corpus input with the live local model."""

    provider = LocalEmbeddingProvider()
    texts = corpus_inputs()
    return recorded.recording_document(provider.identity, texts, provider.embed(texts))


if __name__ == "__main__":
    import os

    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_test")
    django.setup()
    RECORDING_PATH.write_text(json.dumps(record(), indent=1, sort_keys=True) + "\n")
    print(f"recorded {len(corpus_inputs())} vectors to {RECORDING_PATH}")
