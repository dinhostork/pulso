"""Fit a small linear pairwise model, and score orders against past choices (#139).

NumPy on the CPU, no global random state. Recency is a control: Deskdrop does
not record what was on screen, so a new article is chosen often because it was
shown. Comparing articles of a similar age, and giving the rest of that effect
its own weight, keeps it out of the weights of the affinities.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from recommendation.domain.affinity import decay
from recommendation.domain.ranking import RankingParameters
from recommendation.training.situations import HOURS, READ, STRONG, Situation

RECENCY_HALF_LIFE_HOURS = RankingParameters().recency_half_life_hours
Scorer = Callable[[Situation], np.ndarray]


@dataclass(frozen=True)
class FitParameters:
    seed: int = 139
    negatives: int = 20
    #: The largest difference between log(1 + hours) of two articles of a similar age.
    age_band: float = 0.5
    #: How much a choice that stayed a view teaches, against a save, comment, like or follow.
    view_target: float = 0.35
    regularization: float = 0.001


@dataclass(frozen=True)
class Weights:
    strong: float
    read: float
    recency: float


def inputs(situation: Situation) -> np.ndarray:
    features = situation.features
    recency = decay(features[:, HOURS], RECENCY_HALF_LIFE_HOURS)
    return np.stack([features[:, STRONG], features[:, READ], recency], axis=1)


def similar_age(situation: Situation, band: float) -> np.ndarray:
    """The rows of the other candidates that are about as old as the chosen article."""

    ages = np.log1p(situation.features[:, HOURS])
    rows = np.flatnonzero(np.abs(ages - ages[situation.chosen]) < band)
    return rows[rows != situation.chosen]


def _pairs(situations: Sequence[Situation], parameters: FitParameters, same_age: bool):
    differences, importance = [], []
    for number, situation in enumerate(situations):
        rows = (
            similar_age(situation, parameters.age_band)
            if same_age
            else np.delete(np.arange(len(situation.features)), situation.chosen)
        )
        if not len(rows):
            continue
        source = np.random.default_rng([parameters.seed, number])
        rows = np.sort(source.choice(rows, min(parameters.negatives, len(rows)), replace=False))
        values = inputs(situation)
        differences.append(values[situation.chosen] - values[rows])
        target = 1.0 if situation.demonstrated else parameters.view_target
        importance.append(np.full(len(rows), target / len(rows)))
    if not differences:
        raise ValueError("no pair of articles to learn from")
    weights = np.concatenate(importance)
    return np.concatenate(differences), weights / weights.sum()


def fit(
    situations: Sequence[Situation],
    parameters: FitParameters = FitParameters(),
    *,
    same_age: bool = True,
) -> Weights:
    """Minimise the logistic loss of the pairs, with no weight below zero.

    Newton steps on the weights that are free: a weight at zero stays there
    while the loss would push it below.
    """

    x, importance = _pairs(situations, parameters, same_age)
    w, penalty = np.zeros(x.shape[1]), parameters.regularization
    for _ in range(200):
        wrong = 1 / (1 + np.exp(np.clip(x @ w, -50, 50)))
        gradient = penalty * w - x.T @ (importance * wrong)
        curvature = (x * (importance * wrong * (1 - wrong))[:, None]).T @ x
        curvature += penalty * np.eye(len(w))
        free = (w > 0) | (gradient < 0)
        step = np.zeros_like(w)
        if free.any():
            step[free] = np.linalg.solve(curvature[np.ix_(free, free)], gradient[free])
        following = np.maximum(w - step, 0)
        if np.abs(following - w).max() < 1e-10:
            return Weights(*(float(value) for value in following))
        w = following
    raise ArithmeticError("the fit did not converge")


def linear(weights: Weights) -> Scorer:
    vector = np.array([weights.strong, weights.read, weights.recency])
    return lambda situation: inputs(situation) @ vector


def _share_above(scores: np.ndarray, chosen: int, rows: np.ndarray) -> float:
    others = scores[rows]
    return float(((others < scores[chosen]) + 0.5 * (others == scores[chosen])).mean())


#: The measures of `measure`, one column each.
MEASURES = ("similar_age_auc", "auc", "hit_at_10", "reciprocal_rank")


def measure(
    situations: Sequence[Situation], scorer: Scorer, band: float = FitParameters().age_band
) -> np.ndarray:
    """One row for each situation; ties count as half. NaN with under 3 articles of its age."""

    table = np.full((len(situations), len(MEASURES)), np.nan)
    for row, situation in enumerate(situations):
        scores, chosen = scorer(situation), situation.chosen
        if len(near := similar_age(situation, band)) >= 3:
            table[row, 0] = _share_above(scores, chosen, near)
        others = np.delete(np.arange(len(scores)), chosen)
        above = _share_above(scores, chosen, others)
        rank = (1 - above) * len(others)
        table[row, 1:] = above, rank < 10, 1 / (rank + 1)
    return table


@dataclass(frozen=True)
class Interval:
    value: float
    low: float
    high: float


def reader_intervals(
    table: np.ndarray, readers: Sequence[str], *, seed: int, draws: int = 1000
) -> list[Interval]:
    """The mean of each column with a 95% interval, resampling whole readers."""

    names, group = np.unique(np.array(readers), return_inverse=True)
    known = np.isfinite(table)
    totals = np.zeros((len(names), table.shape[1]))
    counts = np.zeros_like(totals)
    np.add.at(totals, group, np.where(known, table, 0))
    np.add.at(counts, group, known)
    source = np.random.default_rng(seed)
    drawn = source.multinomial(len(names), np.full(len(names), 1 / len(names)), size=draws)
    with np.errstate(invalid="ignore", divide="ignore"):
        means = (drawn @ totals) / (drawn @ counts)
        value = totals.sum(axis=0) / counts.sum(axis=0)
    low, high = np.nanpercentile(means, [2.5, 97.5], axis=0)
    return [Interval(*(float(x) for x in item)) for item in zip(value, low, high, strict=True)]
