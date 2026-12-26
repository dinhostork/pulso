"""The published comparison (#139): what the file holds, and the table written from it."""

import json
from pathlib import Path

from recommendation.application.ranking_model import MODEL_PATH
from recommendation.training.deskdrop_model import REPORT_PATH
from recommendation.training.pairwise import MEASURES

MODEL = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
REPORT = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
DESIGN = Path(__file__).resolve().parents[3] / "docs/architecture/recommendation.md"
ORDERS = {
    "model": "Model",
    "rule": "Rule",
    "recency": "Recency only",
    "random": "Random",
    "model_with_recency": "Model with recency",
}


def report_table() -> str:
    lines = []
    for language, label in (("en", "English"), ("pt", "Portuguese")):
        orders = REPORT[language]["orders"]
        for name, title in ORDERS.items():
            near, hits = orders[name]["similar_age_auc"], orders[name]["hit_at_10"]
            cells = [f"{x['value']:.3f} ({x['low']:.3f} to {x['high']:.3f})" for x in (near, hits)]
            lines.append(f"| {label} | {title} | {' | '.join(cells)} |")
    return "\n".join(lines)


def test_the_report_is_about_the_stored_model():
    assert REPORT["ranking_key"] == MODEL["ranking_key"]
    assert REPORT["read_weight_sensitivity"]["as_trained"] == MODEL["weights"]["read"]


def test_the_report_holds_only_counts_and_measures():
    def leaves(value):
        if isinstance(value, dict):
            return [leaf for item in value.values() for leaf in leaves(item)]
        return [value]

    for language in ("en", "pt"):
        whole = REPORT[language]
        assert set(whole["orders"]) == set(ORDERS)
        for part in (whole, whole["demonstrated_interest_only"]):
            assert all(set(order) == set(MEASURES) for order in part["orders"].values())
            assert all(isinstance(leaf, int | float) for leaf in leaves(part))


def test_the_design_publishes_these_figures():
    text = DESIGN.read_text(encoding="utf-8")
    assert report_table() in text
    for language in ("en", "pt"):
        found = REPORT[language]
        assert f"{found['situations']} situations of {found['readers']} readers" in text
