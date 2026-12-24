"""The harbor discussion of the Phase 5 loop (#100): two sides of one point, and a third reason.

The corpus groups (#91) form no counterpoint, so this short scenario proves the
link end to end. All text is fictional. Its vectors were recorded from the
pinned local model; regenerate them after changing a body with

    uv run --locked --group embeddings python -m tests.opinions.loop_scenario
"""

import json
from pathlib import Path

from semantic.local_embeddings import LocalEmbeddingProvider
from tests.opinions.recorded_embeddings import RecordedEmbeddingProvider
from tests.semantic.recorded import read_recording, recording_document

RECORDING_PATH = Path(__file__).resolve().parent / "corpus" / "recorded_loop_embeddings.json"

SHELTER = (
    "The covered shelter will keep ferry passengers dry in winter.",
    "A covered shelter keeps ferry passengers dry during winter storms.",
    "Ferry passengers need a covered shelter to stay dry in winter.",
)
NO_SHELTER = (
    "The covered shelter will not keep ferry passengers dry in winter.",
    "A covered shelter cannot keep ferry passengers dry during winter storms.",
    "Ferry passengers will still get wet in winter under a covered shelter.",
)
DREDGING = (
    "The harbor budget should pay for dredging first.",
    "Spend the harbor budget on dredging before anything else.",
    "Dredging must come first in the harbor budget.",
)
HARBOR = (
    *(("SUPPORT", body) for body in SHELTER),
    *(("OPPOSE", body) for body in (*NO_SHELTER, *DREDGING)),
)


class LoopEmbeddingProvider(RecordedEmbeddingProvider):
    """The corpus recording plus the harbor bodies."""

    def __init__(self):
        super().__init__()
        model_key, _, harbor = read_recording(RECORDING_PATH)
        assert model_key == self.identity.model_key
        self._vectors = {**self._vectors, **harbor}


if __name__ == "__main__":
    texts = [body for _, body in HARBOR]
    provider = LocalEmbeddingProvider()
    document = recording_document(provider.identity, texts, provider.embed(texts))
    RECORDING_PATH.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n")
    print(f"recorded {len(texts)} vectors to {RECORDING_PATH}")
