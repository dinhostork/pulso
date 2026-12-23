"""Identity of one discussion generation: its configuration keys and input signature (#94)."""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationKeys:
    """What produced a generation; any change gives every discussion a new signature."""

    model_key: str
    clustering_key: str
    labeler_key: str


def input_signature(rows: Iterable[tuple[int, int, str]], keys: GenerationKeys) -> str:
    """SHA-256 over the sorted eligible `(opinion_id, revision, position)` and the keys."""

    digest = hashlib.sha256()
    for key in (keys.model_key, keys.clustering_key, keys.labeler_key):
        digest.update(f"{key}\n".encode())
    for opinion_id, revision, position in sorted(rows):
        digest.update(f"{opinion_id}:{revision}:{position}\n".encode())
    return digest.hexdigest()
