"""Replay recorded local-model vectors for the Opinion evaluation corpus, offline (#91).

Grouping, labelling and counterpoint quality are measured with the real
pinned model, because the in-repository deterministic double hashes words and
cannot tell a paraphrase from a same-vocabulary hard negative.

`corpus/recorded_local_embeddings.json` holds one vector per corpus Opinion,
keyed by the SHA-256 of the exact Opinion body, in the format of
`tests.semantic.recorded`. The vectors come from
`semantic.local_embeddings.LocalEmbeddingProvider` at its pinned revision, so
the `RecordedEmbeddingProvider` below carries the real `model_key`. Replaying
needs no model, no network and no optional dependency; any text that was not
recorded fails instead of inventing a vector.

Regenerate after changing a corpus body or the pinned model (needs the
downloaded weights, see `semantic.local_embeddings`):

    uv run --locked --group embeddings python -m tests.opinions.recorded_embeddings

Check that the stored recording is complete, finite, of the stored dimension,
and reproduced bit-for-bit by the local weights, without writing anything:

    uv run --locked --group embeddings python -m tests.opinions.recorded_embeddings --check

The opt-in `local_embedding` test runs the same comparison.
"""

import json
import math
import sys
from pathlib import Path

from semantic.local_embeddings import LocalEmbeddingProvider
from tests.opinions.opinion_corpus import read_corpus
from tests.semantic import recorded
from tests.semantic.recorded import decode, text_key

RECORDING_PATH = Path(__file__).resolve().parent / "corpus" / "recorded_local_embeddings.json"

__all__ = [
    "RECORDING_PATH",
    "RecordedEmbeddingProvider",
    "RecordingError",
    "corpus_inputs",
    "decode",
    "record",
    "recording_problems",
    "text_key",
]


class RecordedEmbeddingProvider(recorded.RecordedEmbeddingProvider):
    identity = LocalEmbeddingProvider.identity
    recording_path = RECORDING_PATH


class RecordingError(RuntimeError):
    """The stored recording does not match the corpus or the local weights."""


def corpus_inputs() -> list[str]:
    """The exact text embedded for every corpus Opinion: its stored body."""

    return [opinion.body for opinion in read_corpus().opinions]


def record() -> dict:
    """Embed every corpus Opinion with the live local model."""

    provider = LocalEmbeddingProvider()
    texts = corpus_inputs()
    return recorded.recording_document(provider.identity, texts, provider.embed(texts))


def recording_problems(document: dict, texts: list[str]) -> list[str]:
    """Why `document` is not a complete, finite recording of `texts`; empty when it is."""

    identity = LocalEmbeddingProvider.identity
    problems = []
    if document.get("model_key") != identity.model_key:
        problems.append(f"model_key is {document.get('model_key')!r}, not {identity.model_key!r}")
    if document.get("dimension") != identity.dimension:
        problems.append(f"dimension is {document.get('dimension')!r}, not {identity.dimension}")
    vectors = document.get("vectors", {})
    keys = {text_key(text) for text in texts}
    if missing := len(keys - set(vectors)):
        problems.append(f"{missing} corpus Opinions have no vector")
    if extra := len(set(vectors) - keys):
        problems.append(f"{extra} vectors belong to no corpus Opinion")
    for key in sorted(keys & set(vectors)):
        vector = decode(vectors[key])
        if len(vector) != identity.dimension:
            problems.append(f"vector {key[:12]} has {len(vector)} values")
        elif not all(math.isfinite(value) for value in vector):
            problems.append(f"vector {key[:12]} is not finite")
    return problems


def _serialize(document: dict) -> str:
    return json.dumps(document, indent=1, sort_keys=True) + "\n"


def _check() -> None:
    texts = corpus_inputs()
    stored = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    if problems := recording_problems(stored, texts):
        raise RecordingError("; ".join(problems))
    live = record()
    changed = [key for key, value in live["vectors"].items() if stored["vectors"][key] != value]
    if changed:
        raise RecordingError(f"{len(changed)} vectors differ from the local weights")
    print(f"recording reproduces all {len(texts)} vectors bit-for-bit")


def _write() -> None:
    document = record()
    if problems := recording_problems(document, corpus_inputs()):
        raise RecordingError("; ".join(problems))
    RECORDING_PATH.write_text(_serialize(document), encoding="utf-8")
    print(f"recorded {len(document['vectors'])} vectors to {RECORDING_PATH}")


if __name__ == "__main__":
    _check() if "--check" in sys.argv[1:] else _write()
