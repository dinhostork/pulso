"""Module boundaries that imports alone can break, checked on the source with `ast`.

- `semantic` is shared infrastructure: it imports no Django and no product module.
- `opinions` and `semantic` never import News internals (`news.application`,
  `news.adapters`); Opinions reaches News only through its declared interfaces.
- `recommendation` depends on read interfaces of News, Reading and Opinions, and
  none of them, nor `semantic`, imports it. Accounts uses only its deletion counts.
"""

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PRODUCT_MODULES = (
    "accounts",
    "api",
    "config",
    "diagnostics",
    "health",
    "news",
    "opinions",
    "reading",
    "recommendation",
)
NEWS_INTERNALS = ("news.application", "news.adapters")
# Declared News read interfaces Opinions may use (module-boundaries.md, opinion-core.md).
NEWS_INTERFACES = ("news.application.story_read", "news.application.story_cursors")
# The read-only ranking signals (recommendation.md, "Signals").
SIGNAL_INTERFACES = (
    "news.application.ranking_reads",
    "opinions.application.ranking_signals",
    "reading.application.ranking_signals",
)

# Declared interfaces Recommendation may use (recommendation.md, "Ownership").
RECOMMENDATION_INTERFACES = (
    "news.application.story_read",
    "reading.application.reading_events",
    # A page of cards with the viewer state, and its wire form (#140).
    "reading.application.feed",
    "reading.serializers",
    # Offline training (#139) and evaluation only; test_ranking_model.py keeps it out of the server.
    "news.domain.embeddings",
)


@dataclass(frozen=True)
class Boundary:
    forbidden: tuple[str, ...]
    allowed: tuple[str, ...] = ()


RULES = {
    "semantic": Boundary(("django", *PRODUCT_MODULES)),
    "news": Boundary(("recommendation",)),
    "reading": Boundary(("recommendation",)),
    "opinions": Boundary((*NEWS_INTERNALS, "recommendation"), NEWS_INTERFACES),
    "accounts": Boundary(("recommendation",), ("recommendation.application.account_counts",)),
    "recommendation": Boundary(
        ("accounts", "diagnostics", "news", "opinions", "reading"),
        (*RECOMMENDATION_INTERFACES, *SIGNAL_INTERFACES),
    ),
}


def imported_modules(source: str) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _within(name: str, prefixes: tuple[str, ...]) -> bool:
    return any(name == prefix or name.startswith(f"{prefix}.") for prefix in prefixes)


def violations(source: str, package: str) -> list[str]:
    boundary = RULES[package]
    return [
        name
        for name in sorted(imported_modules(source))
        if _within(name, boundary.forbidden) and not _within(name, boundary.allowed)
    ]


@pytest.mark.parametrize("package", sorted(RULES))
def test_package_respects_its_import_boundary(package):
    problems = {
        str(path.relative_to(BACKEND)): found
        for path in sorted((BACKEND / package).rglob("*.py"))
        if (found := violations(path.read_text(encoding="utf-8"), package))
    }
    assert problems == {}


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from news.application.story_ports import ExtractorModel\n", "opinions"),
        ("import news.adapters.rss\n", "opinions"),
        ("from django.conf import settings\n", "semantic"),
        ("from news.models import Story\n", "semantic"),
        ("from news.application.story_read import story_participation_state\n", "semantic"),
        ("import recommendation\n", "semantic"),
        ("from recommendation.models import InterestProfile\n", "news"),
        ("from recommendation import models\n", "reading"),
        ("import recommendation.domain.areas\n", "opinions"),
        ("from recommendation.models import InterestProfile\n", "accounts"),
        ("from news.models import Story\n", "recommendation"),
        ("from news.application.story_refresh import refresh_story\n", "recommendation"),
        ("from reading.models import Bookmark\n", "recommendation"),
        ("from reading.application.event_batches import store_events\n", "recommendation"),
        ("from opinions.application.pulse import pulse_for_viewer\n", "recommendation"),
        ("from reading.application.bookmarks import list_bookmarks\n", "recommendation"),
        ("from news.application.ranking_reads import story_vectors\n", "opinions"),
        ("from opinions.models import Position\n", "recommendation"),
        ("from opinions.domain.lifecycle import PositionValue\n", "recommendation"),
    ],
)
def test_checker_detects_an_injected_forbidden_import(source, package):
    assert violations(source, package)


def test_declared_news_interface_is_allowed_for_opinions():
    source = "from news.application.story_read import story_participation_state\n"
    assert violations(source, "opinions") == []


def test_reading_event_interface_is_allowed_for_recommendation():
    source = "from reading.application.reading_events import store_reading_events\n"
    assert violations(source, "recommendation") == []


def test_signal_interfaces_are_allowed_for_recommendation():
    source = "".join(f"import {name}\n" for name in SIGNAL_INTERFACES)
    assert violations(source, "recommendation") == []


def test_deletion_counts_are_allowed_for_accounts():
    source = "from recommendation.application.account_counts import account_recommendation_counts\n"
    assert violations(source, "accounts") == []
