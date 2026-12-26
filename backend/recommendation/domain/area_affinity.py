"""How close Stories are to each interest area. Pure: arrays in, array out.

The result influences order only. It is an estimate, wrong often enough that it
is never stored on a Story or shown as its label (ADR-0019).
"""

import numpy as np


def _unit(rows: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(rows, axis=-1, keepdims=True)
    # A zero row, such as a Story equal to the mean, has no direction: it stays zero.
    return np.divide(rows, norms, out=np.zeros_like(rows), where=norms > 0)


def unit_mean(vectors: np.ndarray) -> np.ndarray:
    """The mean direction of the candidates, to centre on."""

    return _unit(np.asarray(vectors, dtype=np.float64)).mean(axis=0)


def directions(vectors: np.ndarray, mean: np.ndarray | None = None) -> np.ndarray:
    """Unit rows whose products are cosine similarities, centred on `mean` when given."""

    rows = _unit(np.asarray(vectors, dtype=np.float64))
    return rows if mean is None else _unit(rows - mean)


def area_similarities(
    vectors: np.ndarray, areas: np.ndarray, mean: np.ndarray | None = None
) -> np.ndarray:
    """Cosine similarity of each Story (row) with each area (column), from -1 to 1.

    Every news text shares a direction that makes raw similarities close to each
    other. `mean`, from `unit_mean` over the candidates, is subtracted from both
    sides to remove it; `None` compares the vectors as they are.
    """

    return directions(vectors, mean) @ directions(areas, mean).T
