"""The recorded reference vector of each interest area (#133).

`data/area_phrases.json` holds neutral phrases for each area, and
`data/area_vectors.json` one vector for each area and embedding model: the mean
direction of its phrases. `areas_key` identifies the phrases and the model, so
neither file can change alone. Reading them needs no model and no network, and
no request ever embeds a text.

Record again after changing a phrase or the pinned model (needs the downloaded
weights, see `semantic.local_embeddings`):

    uv run --locked --group embeddings python -m recommendation.application.area_vectors

Add `--check` to compare the file with the local weights without writing. The
quantized model is not bit-stable across environments, so the comparison allows
`TOLERANCE` for each value.
"""

import hashlib
import json
import logging
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from recommendation.domain.areas import InterestArea
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.ports import EmbeddingProvider
from semantic.vectors import decode_vector, encode_vector

DATA = Path(__file__).resolve().parents[1] / "data"
PHRASES_PATH = DATA / "area_phrases.json"
VECTORS_PATH = DATA / "area_vectors.json"
TOLERANCE = 0.002
logger = logging.getLogger("pulso.recommendation.areas")


@dataclass(frozen=True)
class AreaVectors:
    areas_key: str
    #: One read-only row for each area, in `InterestArea` order.
    matrix: np.ndarray


@cache
def area_phrases() -> dict[str, tuple[str, ...]]:
    phrases = json.loads(PHRASES_PATH.read_text(encoding="utf-8"))["phrases"]
    return {area.value: tuple(phrases[area.value]) for area in InterestArea}


def areas_key(model_key: str, phrases: dict[str, tuple[str, ...]]) -> str:
    content = json.dumps([model_key, list(phrases.items())], ensure_ascii=False)
    return f"areas-v1:{hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]}"


@cache
def area_vectors(model_key: str) -> AreaVectors | None:
    """The area vectors of one model, or None when none match the current phrases.

    Without them areas contribute nothing and ranking still works. The cache
    makes the warning appear once for each process and model.
    """

    key = areas_key(model_key, area_phrases())
    entry = json.loads(VECTORS_PATH.read_text(encoding="utf-8")).get(model_key)
    if entry is None or entry["areas_key"] != key:
        logger.warning(
            "Interest areas have no reference vectors",
            extra={
                "operation": "area_vectors_load",
                "outcome": "missing" if entry is None else "outdated",
                "model_key": model_key,
                "areas_key": key,
            },
        )
        return None
    matrix = np.array([decode_vector(entry["vectors"][area.value]) for area in InterestArea])
    matrix.flags.writeable = False
    return AreaVectors(areas_key=key, matrix=matrix)


def recorded_entry(provider: EmbeddingProvider) -> dict:
    """Embed the phrases with a live model."""

    phrases, model_key = area_phrases(), provider.identity.model_key
    vectors = {}
    for area, texts in phrases.items():
        rows = np.array(provider.embed(texts))
        mean = (rows / np.linalg.norm(rows, axis=1, keepdims=True)).mean(axis=0)
        vectors[area] = encode_vector(mean / np.linalg.norm(mean))
    return {"areas_key": areas_key(model_key, phrases), "vectors": vectors}


def largest_difference(left: dict, right: dict) -> float:
    return max(
        float(
            np.abs(np.subtract(decode_vector(value), decode_vector(right["vectors"][area]))).max()
        )
        for area, value in left["vectors"].items()
    )


def main(check: bool) -> None:
    provider = LocalEmbeddingProvider()
    model_key, entry = provider.identity.model_key, recorded_entry(provider)
    stored = json.loads(VECTORS_PATH.read_text(encoding="utf-8")) if VECTORS_PATH.exists() else {}
    if not check:
        document = json.dumps(stored | {model_key: entry}, indent=1, sort_keys=True) + "\n"
        VECTORS_PATH.write_text(document, encoding="utf-8")
        print(f"recorded {len(entry['vectors'])} area vectors as {entry['areas_key']}")
        return
    current = stored.get(model_key)
    if current is None or current["areas_key"] != entry["areas_key"]:
        raise SystemExit("the stored vectors do not match the phrases or the model")
    if (difference := largest_difference(current, entry)) > TOLERANCE:
        raise SystemExit(f"the stored vectors differ from the local weights by {difference}")
    print(f"area vectors match the local weights; largest difference {difference}")


if __name__ == "__main__":
    main("--check" in sys.argv[1:])
