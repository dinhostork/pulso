"""Choose the Opinions quoted for a Perspective (#95).

Only closeness to the group's centre counts. Represents me marks, replies and
recency are not inputs, so no signal of popularity can reach the choice
(ADR-0015). See docs/architecture/opinion-engine.md, "Labels and
representatives".
"""

from collections.abc import Mapping

MAX_REPRESENTATIVES = 3


def representative_ranks(similarities: Mapping[int, float]) -> dict[int, int]:
    """Opinion ID -> rank from 1, for the most similar members; ties by Opinion ID."""

    ordered = sorted(similarities, key=lambda opinion_id: (-similarities[opinion_id], opinion_id))
    return {
        opinion_id: rank for rank, opinion_id in enumerate(ordered[:MAX_REPRESENTATIVES], start=1)
    }
