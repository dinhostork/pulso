"""Replay recorded local-model vectors for the ranking corpus, offline (#129).

`corpus/recorded_local_embeddings.json` holds one vector per corpus Story,
keyed by the SHA-256 of the exact text News would embed, in the format of
`tests.semantic.recorded`. Replaying needs no model and no network. A text that
was not recorded fails instead of inventing a vector, so neither the corpus nor
the recording can change alone.

Regenerate after changing a Story text or the pinned model (needs the
downloaded weights, see `semantic.local_embeddings`):

    uv run --locked --group embeddings python -m tests.recommendation.recorded_embeddings

Add `--check` to compare the stored vectors with the local weights without
writing anything. The quantized model is not bit-stable across environments, so
the comparison allows `TOLERANCE` for each value.
"""

import json
import sys
from pathlib import Path

from semantic.local_embeddings import LocalEmbeddingProvider
from tests.recommendation.ranking_corpus import RankingCorpus, read_corpus
from tests.semantic import recorded

#: Far below any difference that could reorder Stories; drift of 0.0005 was seen (#129).
TOLERANCE = 0.002

RECORDING_PATH = Path(__file__).resolve().parent / "corpus" / "recorded_local_embeddings.json"


class RecordedEmbeddingProvider(recorded.RecordedEmbeddingProvider):
    identity = LocalEmbeddingProvider.identity
    recording_path = RECORDING_PATH


def corpus_inputs() -> list[str]:
    return [story.embedding_input for story in read_corpus().stories.values()]


def corpus_vectors(corpus: RankingCorpus) -> dict[str, tuple[float, ...]]:
    """Story id -> its recorded vector."""

    stories = list(corpus.stories.values())
    vectors = RecordedEmbeddingProvider().embed([story.embedding_input for story in stories])
    return {story.id: vector for story, vector in zip(stories, vectors, strict=True)}


def recording_problems(document: dict, texts: list[str]) -> list[str]:
    return recorded.recording_problems(
        document, texts, LocalEmbeddingProvider.identity, noun="Story"
    )


def record() -> dict:
    """Embed every corpus Story with the live local model."""

    provider, texts = LocalEmbeddingProvider(), corpus_inputs()
    return recorded.recording_document(provider.identity, texts, provider.embed(texts))


def largest_difference(left: dict, right: dict) -> float:
    """The largest gap between two recordings of the same texts, over every value."""

    if left["vectors"].keys() != right["vectors"].keys():
        raise ValueError("the recordings cover different texts")
    return max(
        abs(a - b)
        for key, encoded in left["vectors"].items()
        for a, b in zip(
            recorded.decode(encoded), recorded.decode(right["vectors"][key]), strict=True
        )
    )


def main(check: bool) -> None:
    document = record()
    if problems := recording_problems(document, corpus_inputs()):
        raise SystemExit("; ".join(problems))
    if not check:
        text = json.dumps(document, indent=1, sort_keys=True) + "\n"
        RECORDING_PATH.write_text(text, encoding="utf-8")
        print(f"recorded {len(document['vectors'])} vectors")
        return
    stored = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    if problems := recording_problems(stored, corpus_inputs()):
        raise SystemExit("; ".join(problems))
    if (difference := largest_difference(stored, document)) > TOLERANCE:
        raise SystemExit(f"the stored recording differs from the local weights by {difference}")
    print(f"recording matches the local weights; largest difference {difference}")


if __name__ == "__main__":
    main("--check" in sys.argv[1:])
