"""Module boundaries that imports alone can break, checked on the source with `ast`.

- `semantic` is shared infrastructure: it imports no Django and no product module.
- `opinions` and `semantic` never import News internals (`news.application`,
  `news.adapters`); Opinions reaches News only through its declared interfaces.
"""

import ast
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
)
NEWS_INTERNALS = ("news.application", "news.adapters")
# Declared News read interfaces Opinions may use (module-boundaries.md, opinion-core.md).
NEWS_INTERFACES = ("news.application.story_read", "news.application.story_cursors")

RULES = {
    "semantic": ("django", *PRODUCT_MODULES),
    "opinions": NEWS_INTERNALS,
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


def violations(source: str, forbidden: tuple[str, ...]) -> list[str]:
    found = []
    for name in sorted(imported_modules(source)):
        if any(name == allowed or name.startswith(f"{allowed}.") for allowed in NEWS_INTERFACES):
            continue
        if any(name == prefix or name.startswith(f"{prefix}.") for prefix in forbidden):
            found.append(name)
    return found


@pytest.mark.parametrize("package", sorted(RULES))
def test_package_respects_its_import_boundary(package):
    problems = {
        str(path.relative_to(BACKEND)): found
        for path in sorted((BACKEND / package).rglob("*.py"))
        if (found := violations(path.read_text(encoding="utf-8"), RULES[package]))
    }
    assert problems == {}


@pytest.mark.parametrize(
    ("source", "package"),
    [
        ("from news.application.story_ports import ExtractorModel\n", "opinions"),
        ("import news.adapters.rss\n", "opinions"),
        ("from django.conf import settings\n", "semantic"),
        ("from news.models import Story\n", "semantic"),
    ],
)
def test_checker_detects_an_injected_forbidden_import(source, package):
    assert violations(source, RULES[package])


def test_declared_news_interface_is_allowed_for_opinions():
    source = "from news.application.story_read import story_participation_state\n"
    assert violations(source, RULES["opinions"]) == []
