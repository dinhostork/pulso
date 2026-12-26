"""The trained weights the server ranks with (#139).

`data/ranking_model.json` is written by `recommendation.training.deskdrop_model`
and holds two weights, where they come from and the data licence. Without a
usable file ranking falls back to the rule; it never fails.
"""

import hashlib
import json
import logging
import math
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path

from recommendation.domain.affinity import AffinityParameters
from recommendation.domain.ranking import KindWeights, RankingParameters
from recommendation.domain.signals import LONG_READ_WEIGHT, OPEN_WEIGHT, STRONG_WEIGHT

MODEL_PATH = Path(__file__).resolve().parents[1] / "data" / "ranking_model.json"
SCHEMA_VERSION = 1
#: A read may count more than a save, but a value beyond this is a broken file.
MAX_READ_WEIGHT = 5.0
logger = logging.getLogger("pulso.recommendation.model")


@dataclass(frozen=True)
class RankingModel:
    #: None when ranking must use the rule.
    weights: KindWeights | None
    #: Why, as in the log; None when the model is usable.
    problem: str | None = None


def feature_key() -> str:
    """Identifies how affinities are computed; weights learned from others mean nothing here."""

    content = json.dumps(
        [asdict(AffinityParameters()), [STRONG_WEIGHT, LONG_READ_WEIGHT, OPEN_WEIGHT]],
        sort_keys=True,
    )
    return f"features-v1:{hashlib.sha256(content.encode()).hexdigest()[:16]}"


def hand_set_weights() -> dict[str, float]:
    """What the data has no evidence for. These values are the rule's, recorded for the reader."""

    parameters = RankingParameters()
    return {
        "chosen_area": parameters.affinity.area_weight,
        "read_over_30_seconds_or_source_open": LONG_READ_WEIGHT,
        "open_or_shorter_read": OPEN_WEIGHT,
        "dismissal_penalty": parameters.dismissal_penalty,
        "repeated_exposure_recency": parameters.repeated_recency,
    }


def _weights(document: dict) -> KindWeights | None:
    learned = document.get("weights")
    if document.get("schema_version") != SCHEMA_VERSION or not isinstance(learned, dict):
        return None
    read = learned.get("read")
    # Strong signals are the unit, so any other value was not written by the command.
    if set(learned) != {"strong", "read"} or learned["strong"] != 1:
        return None
    if isinstance(read, bool) or not isinstance(read, int | float) or not math.isfinite(read):
        return None
    return KindWeights(read=float(read)) if 0 <= read <= MAX_READ_WEIGHT else None


@cache
def ranking_model(model_key: str) -> RankingModel:
    """The model for vectors of `model_key`, or the reason why ranking must use the rule.

    The cache reads the file, and logs a problem, once for each process and key.
    """

    weights = None
    try:
        document = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
        weights = _weights(document) if isinstance(document, dict) else None
        outcome = "ok" if weights is not None else "invalid"
    except OSError:
        outcome = "missing"
    except ValueError:
        outcome = "invalid"
    if weights is not None and document.get("model_key") != model_key:
        outcome = "other_embedding_model"
    elif weights is not None and document.get("feature_key") != feature_key():
        outcome = "outdated"
    if weights is not None and outcome == "ok":
        return RankingModel(weights)
    logger.warning(
        "The ranking model cannot be used; the rule ranks instead",
        extra={"operation": "ranking_model_load", "outcome": outcome, "model_key": model_key},
    )
    return RankingModel(None, outcome)
