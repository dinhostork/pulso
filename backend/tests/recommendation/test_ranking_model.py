"""The stored ranking model (#139): the file, how the server reads it, and its boundary."""

import ast
import json
import logging
from pathlib import Path

import pytest

from recommendation.application import ranking_model as module
from recommendation.application.area_vectors import area_vectors
from recommendation.application.ranking_model import (
    MODEL_PATH,
    feature_key,
    hand_set_weights,
    ranking_model,
)
from recommendation.domain.ranking import KindWeights, RankingParameters, ranking_key
from recommendation.training import deskdrop_model
from recommendation.training.deskdrop import FILE_HASHES
from semantic.local_embeddings import LocalEmbeddingProvider

MODEL_KEY = LocalEmbeddingProvider.identity.model_key
BACKEND = Path(__file__).resolve().parents[2]
DOCUMENT = json.loads(MODEL_PATH.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def fresh_cache():
    ranking_model.cache_clear()
    yield
    ranking_model.cache_clear()


@pytest.fixture
def warnings():
    records = []
    handler = logging.Handler()
    handler.emit = records.append
    module.logger.addHandler(handler)
    yield records
    module.logger.removeHandler(handler)


# --- the stored file -----------------------------------------------------------------


def test_the_stored_model_is_usable_and_matches_the_code():
    """After a change that fails here, run the training command again."""

    read = DOCUMENT["weights"]["read"]
    assert ranking_model(MODEL_KEY).weights == KindWeights(read=read)
    assert DOCUMENT["feature_key"] == feature_key()
    assert DOCUMENT["hand_set"] == hand_set_weights()
    # If only the mix, the limits or the area phrases changed, the weights still
    # hold: write the new key by hand.
    assert DOCUMENT["ranking_key"] == ranking_key(
        RankingParameters(), area_vectors(MODEL_KEY).areas_key, KindWeights(read=read)
    )


def test_the_stored_model_holds_exactly_the_documented_fields():
    assert set(DOCUMENT) == {
        "schema_version",
        "ranking_key",
        "model_key",
        "feature_key",
        "weights",
        "hand_set",
        "training",
        "notice",
    }
    assert set(DOCUMENT["training"]) == {
        "dataset",
        "language",
        "files",
        "parameters",
        "situations",
        "readers",
    }
    assert DOCUMENT["training"]["files"] == FILE_HASHES
    assert DOCUMENT["training"]["language"] == "en"
    assert DOCUMENT["notice"] == deskdrop_model.NOTICE


def test_the_notice_names_the_dataset_its_source_and_its_licences():
    text = (BACKEND.parent / "docs/licenses/deskdrop.md").read_text(encoding="utf-8")
    for part in (
        "Articles sharing and reading from CI&T Deskdrop",
        "https://www.kaggle.com/datasets/gspmoreira/articles-sharing-reading-from-cit-deskdrop",
        "https://opendatacommons.org/licenses/dbcl/1-0/",
        "https://opendatacommons.org/licenses/odbl/1-0/",
    ):
        assert part in DOCUMENT["notice"] and part in text


# --- falling back to the rule --------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "outcome"),
    [
        (None, "missing"),
        ("", "invalid"),
        ("[]", "invalid"),
        (b"\xff", "invalid"),
        ({"schema_version": 2}, "invalid"),
        ({"weights": None}, "invalid"),
        ({"weights": {"read": 0.5}}, "invalid"),
        ({"weights": {"strong": 2.0, "read": 0.5}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": -0.1}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": 5.1}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": True}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": "1"}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": float("nan")}}, "invalid"),
        ({"weights": {"strong": 1.0, "read": 0.5, "recency": 1.0}}, "invalid"),
        ({"model_key": "another"}, "other_embedding_model"),
        ({"feature_key": "features-v1:0"}, "outdated"),
    ],
)
def test_an_unusable_file_means_the_rule_and_one_warning(
    tmp_path, monkeypatch, warnings, content, outcome
):
    path = tmp_path / "model.json"
    monkeypatch.setattr(module, "MODEL_PATH", path)
    if isinstance(content, dict):
        content = json.dumps(DOCUMENT | content)
    if content is not None:
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    for _ in range(2):
        assert ranking_model(MODEL_KEY) == module.RankingModel(None, outcome)
    assert [(item.operation, item.outcome) for item in warnings] == [
        ("ranking_model_load", outcome)
    ]


# --- boundary ------------------------------------------------------------------------


def test_only_offline_code_imports_training_evaluation_or_the_article_input_rule():
    """The server must not depend on the offline packages, nor embed a text."""

    offline = ("recommendation.training", "recommendation.evaluation", "news.domain.embeddings")
    command = BACKEND / "recommendation/management/commands/recommendation_compare.py"
    found = {}
    for package in ("accounts", "config", "news", "opinions", "reading", "recommendation"):
        for path in (BACKEND / package).rglob("*.py"):
            if {"training", "evaluation"} & set(path.parts) or path == command:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                if used := [name for name in names if name.startswith(offline)]:
                    found.setdefault(package, []).extend(used)
    assert set(found) <= {"news"}
    assert set(found.get("news", ())) <= {"news.domain.embeddings"}
