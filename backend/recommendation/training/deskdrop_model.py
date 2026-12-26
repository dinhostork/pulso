"""Train the ranking model on CI&T Deskdrop, and publish its comparison (#139).

Download the dataset yourself (docs/licenses/deskdrop.md) and unpack its two
CSV files outside this repository. The embedding model must be downloaded too
(`semantic.local_embeddings`). From `backend/`:

    uv run --locked --group embeddings python -m recommendation.training.deskdrop_model \
        fit --data DIRECTORY --cache DIRECTORY

`fit` writes `recommendation/data/ranking_model.json`. It never scores the
held-out part. `report` does, once: it writes `ranking_model_report.json` and
refuses to replace it. Vectors are kept only in the cache directory. Nothing
here prints or writes a text, title, URL, vector or reader ID.
"""

import argparse
import hashlib
import json
import math
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from config.common import NEWS_EMBEDDING_MAX_INPUT_CHARS
from news.domain.embeddings import article_embedding_input
from recommendation.application.area_vectors import area_vectors
from recommendation.application.ranking_model import (
    MODEL_PATH,
    SCHEMA_VERSION,
    feature_key,
    hand_set_weights,
)
from recommendation.domain.ranking import KindWeights, RankingParameters, ranking_key
from recommendation.training.deskdrop import (
    FILE_HASHES,
    DatasetError,
    Deskdrop,
    SharedArticle,
    read_deskdrop,
)
from recommendation.training.pairwise import (
    MEASURES,
    FitParameters,
    Weights,
    fit,
    linear,
    measure,
    reader_intervals,
)
from recommendation.training.situations import (
    HELD_OUT_FROM,
    Replay,
    Situation,
    development_part,
    held_out_part,
    replay,
)
from semantic.local_embeddings import LocalEmbeddingProvider
from semantic.ports import EmbeddingError, EmbeddingProvider
from semantic.vectors import embed_texts

REPOSITORY = Path(__file__).resolve().parents[3]
REPORT_PATH = MODEL_PATH.with_name("ranking_model_report.json")
EMBEDDING_BATCH = 16
PARAMETERS = FitParameters()
NOTICE = (
    'Trained on "Articles sharing and reading from CI&T Deskdrop" '
    "(https://www.kaggle.com/datasets/gspmoreira/articles-sharing-reading-from-cit-deskdrop), "
    "made available under the Database Contents License (DbCL) 1.0 "
    "(https://opendatacommons.org/licenses/dbcl/1-0/) and the Open Database License (ODbL) 1.0 "
    "(https://opendatacommons.org/licenses/odbl/1-0/)."
)


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def article_vectors(
    articles: Sequence[SharedArticle], provider: EmbeddingProvider, cache: Path
) -> np.ndarray:
    """One vector for each article, with the input rule of Pulso's Articles; cached locally."""

    texts = [
        article_embedding_input(
            title=article.title,
            description="",
            body_text=article.text,
            max_chars=NEWS_EMBEDDING_MAX_INPUT_CHARS,
        )
        for article in articles
    ]
    content = hashlib.sha256(provider.identity.model_key.encode())
    for text in texts:
        content.update(hashlib.sha256(text.encode()).digest())
    path = cache / f"deskdrop-vectors-{content.hexdigest()[:24]}.npy"
    if path.is_file():
        return np.load(path, allow_pickle=False).astype(np.float64)
    started = time.monotonic()
    # Texts of one length go together, so little is spent on padding.
    order = sorted(range(len(texts)), key=lambda n: (len(texts[n]), n))
    vectors = np.zeros((len(texts), provider.identity.dimension), dtype=np.float32)
    vectors[order] = embed_texts(
        provider,
        [texts[n] for n in order],
        max_chars=NEWS_EMBEDDING_MAX_INPUT_CHARS,
        max_batch=EMBEDDING_BATCH,
    )
    cache.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_suffix(".tmp.npy")
    np.save(unfinished, vectors)
    unfinished.replace(path)
    _log(f"embedded {len(texts)} articles in {time.monotonic() - started:.0f} s")
    return vectors.astype(np.float64)


def _document(content: dict) -> str:
    return json.dumps(content, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def _readers(situations: Sequence[Situation]) -> int:
    return len({situation.reader_id for situation in situations})


def _development(data: Deskdrop, vectors: np.ndarray, processes: int | None) -> Replay:
    return replay(development_part(data), vectors, processes=processes)


def _read_weight(weights: Weights) -> float:
    """The weight of a read against a strong signal, the only number the model learns."""

    if weights.strong <= 0:
        raise ArithmeticError("strong signals had no weight, so nothing can be compared with them")
    # Two decimals: vectors differ slightly between machines, and more would be noise.
    return round(weights.read / weights.strong, 2)


def train(
    directory: Path,
    provider: EmbeddingProvider,
    cache: Path,
    *,
    expected: Mapping[str, str] = FILE_HASHES,
    processes: int | None = None,
) -> dict:
    """The model document. The same files and vectors always give the same one."""

    data = read_deskdrop(directory, "en", expected=expected)
    vectors = article_vectors(data.articles, provider, cache)
    started = time.monotonic()
    development = _development(data, vectors, processes)
    read = _read_weight(fit(development.situations, PARAMETERS))
    _log(
        f"fitted {len(development.situations)} situations "
        f"in {time.monotonic() - started:.0f} s; {development.skipped} skipped"
    )
    model_key = provider.identity.model_key
    areas = area_vectors(model_key)
    return {
        "schema_version": SCHEMA_VERSION,
        "ranking_key": ranking_key(
            RankingParameters(), areas.areas_key if areas else None, KindWeights(read=read)
        ),
        "model_key": model_key,
        "feature_key": feature_key(),
        "weights": {"strong": 1.0, "read": read},
        "hand_set": hand_set_weights(),
        "training": {
            "dataset": "CI&T Deskdrop",
            "language": "en",
            "files": dict(expected),
            "parameters": asdict(PARAMETERS),
            "situations": len(development.situations),
            "readers": _readers(development.situations),
        },
        "notice": NOTICE,
    }


def _random_order(situation: Situation) -> np.ndarray:
    return np.random.default_rng([PARAMETERS.seed, situation.at, situation.chosen]).random(
        len(situation.features)
    )


def _compare(situations: Sequence[Situation], orders: Mapping, model: str, rule: str) -> dict:
    readers = [situation.reader_id for situation in situations]
    tables = {name: measure(situations, scorer) for name, scorer in orders.items()}

    def summary(table: np.ndarray) -> dict:
        intervals = reader_intervals(table, readers, seed=PARAMETERS.seed)
        return {
            name: {
                # Without any situation to measure there is no number, and JSON has no NaN.
                key: round(value, 3) if math.isfinite(value) else None
                for key, value in asdict(interval).items()
            }
            for name, interval in zip(MEASURES, intervals, strict=True)
        }

    first = next(iter(tables.values()))
    return {
        "situations": len(situations),
        "situations_with_similar_age": int(np.isfinite(first[:, 0]).sum()),
        "readers": _readers(situations),
        "orders": {name: summary(table) for name, table in tables.items()},
        "model_minus_rule": summary(tables[model] - tables[rule]),
    }


def report(
    model: dict,
    directory: Path,
    provider: EmbeddingProvider,
    cache: Path,
    *,
    expected: Mapping[str, str] = FILE_HASHES,
    processes: int | None = None,
) -> dict:
    """Compare the stored model with simple orders on the held-out part."""

    if (model["model_key"], model["feature_key"]) != (provider.identity.model_key, feature_key()):
        raise DatasetError("the stored model was trained for other vectors or features")
    result: dict = {
        "schema_version": SCHEMA_VERSION,
        "ranking_key": model["ranking_key"],
        "measures": list(MEASURES),
        "interval": "95%, 1000 resamples of whole readers",
    }
    orders = {
        "model": linear(Weights(1.0, model["weights"]["read"], 0.0)),
        "rule": linear(Weights(1.0, 1.0, 0.0)),
        "recency": linear(Weights(0.0, 0.0, 1.0)),
        "random": _random_order,
    }
    # Portuguese is information for a later phase: it trains nothing.
    for language in ("en", "pt"):
        data = read_deskdrop(directory, language, expected=expected)
        vectors = article_vectors(data.articles, provider, cache)
        if language == "en":
            learned = _development(data, vectors, processes).situations
            with_recency = fit(learned, PARAMETERS, same_age=False)
            orders["model_with_recency"] = linear(with_recency)
            result["with_recency"] = {
                "read": _read_weight(with_recency),
                "recency": round(with_recency.recency / with_recency.strong, 2),
            }
            result["read_weight_sensitivity"] = {
                "as_trained": _read_weight(fit(learned, PARAMETERS)),
                "views_teach_as_much_as_saves": _read_weight(
                    fit(learned, replace(PARAMETERS, view_target=1.0))
                ),
                "without_control_for_age": _read_weight(with_recency),
            }
        held_out = replay(held_out_part(data), vectors, since=HELD_OUT_FROM, processes=processes)
        situations = held_out.situations
        result[language] = _compare(situations, orders, "model", "rule") | {
            "skipped": held_out.skipped
        }
        shown = [situation for situation in situations if situation.demonstrated]
        result[language]["demonstrated_interest_only"] = _compare(shown, orders, "model", "rule")
    return result


def _outside(value: str) -> Path:
    path = Path(value).expanduser().resolve()
    if path.is_relative_to(REPOSITORY):
        raise argparse.ArgumentTypeError("must be outside the repository")
    return path


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m recommendation.training.deskdrop_model")
    parser.add_argument("step", choices=("fit", "report"))
    parser.add_argument("--data", type=_outside, required=True, help="directory of the CSV files")
    parser.add_argument("--cache", type=_outside, required=True, help="directory for vectors")
    options = parser.parse_args(arguments)
    provider = LocalEmbeddingProvider()
    try:
        if options.step == "fit":
            model = train(options.data, provider, options.cache)
            MODEL_PATH.write_text(_document(model), encoding="utf-8")
            print(f"wrote {MODEL_PATH.name}: {model['ranking_key']}, {model['weights']}")
            return
        if REPORT_PATH.exists():
            raise DatasetError(
                f"{REPORT_PATH.name} exists: the held-out part was already used. Delete it only "
                "to repeat the same report, never to choose between models"
            )
        model = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
        result = report(model, options.data, provider, options.cache)
        REPORT_PATH.write_text(_document(result), encoding="utf-8")
        print(f"wrote {REPORT_PATH.name}")
    except (DatasetError, EmbeddingError, ArithmeticError) as error:
        raise SystemExit(f"error: {error}") from None


if __name__ == "__main__":
    main()
