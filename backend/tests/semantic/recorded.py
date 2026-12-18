"""Replay recorded embedding vectors offline, for corpora measured with the real model.

A recording is a JSON document `{model_key, dimension, vectors}` whose
`vectors` map the SHA-256 of each exact input text to a little-endian float32
vector in base64. A `RecordedEmbeddingProvider` has the identity of the model
that produced the recording, so rows it writes carry the real `model_key`. It
needs no model, no network and no optional dependency, and any text that was
not recorded fails instead of inventing a vector.
"""

import base64
import hashlib
import json
import struct
from collections.abc import Sequence
from functools import cache
from pathlib import Path

from semantic.ports import EmbeddingModel, Vector


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def encode(vector: Sequence[float]) -> str:
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode("ascii")


def decode(encoded: str) -> Vector:
    data = base64.b64decode(encoded)
    return tuple(struct.unpack(f"<{len(data) // 4}f", data))


@cache
def read_recording(path: Path) -> tuple[str, int, dict[str, Vector]]:
    document = json.loads(path.read_text(encoding="utf-8"))
    vectors = {key: decode(value) for key, value in document["vectors"].items()}
    return document["model_key"], document["dimension"], vectors


def recording_document(identity: EmbeddingModel, texts: Sequence[str], vectors) -> dict:
    return {
        "model_key": identity.model_key,
        "dimension": identity.dimension,
        "vectors": {text_key(text): encode(vector) for text, vector in zip(texts, vectors)},
    }


class RecordedEmbeddingProvider:
    """Replays one recording; subclasses set `identity` and `recording_path`."""

    identity: EmbeddingModel
    recording_path: Path

    def __init__(self):
        model_key, dimension, self._vectors = read_recording(self.recording_path)
        if (model_key, dimension) != (self.identity.model_key, self.identity.dimension):
            raise ValueError("recorded vectors belong to a different model")

    def embed(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        return tuple(self._vectors[text_key(text)] for text in texts)
