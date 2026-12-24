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
import math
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


def recording_problems(
    document: dict, texts: Sequence[str], identity: EmbeddingModel, *, noun: str
) -> list[str]:
    """Why `document` is not a complete, finite recording of `texts`; empty when it is."""

    problems = []
    if document.get("model_key") != identity.model_key:
        problems.append(f"model_key is {document.get('model_key')!r}, not {identity.model_key!r}")
    if document.get("dimension") != identity.dimension:
        problems.append(f"dimension is {document.get('dimension')!r}, not {identity.dimension}")
    vectors = document.get("vectors", {})
    keys = {text_key(text) for text in texts}
    if missing := len(keys - set(vectors)):
        problems.append(f"{missing} corpus texts ({noun}) have no vector")
    if extra := len(set(vectors) - keys):
        problems.append(f"{extra} vectors belong to no corpus {noun}")
    for key in sorted(keys & set(vectors)):
        vector = decode(vectors[key])
        if len(vector) != identity.dimension:
            problems.append(f"vector {key[:12]} has {len(vector)} values")
        elif not all(math.isfinite(value) for value in vector):
            problems.append(f"vector {key[:12]} is not finite")
    return problems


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
