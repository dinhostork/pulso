"""Read the two CI&T Deskdrop files as untrusted data (#139).

Only what training needs leaves this module: reader, article, kind and time of
each interaction, and the time, language, title and text of each article.
Session, User-Agent, region, country, URL and author are dropped here. Errors
name a file and a line, never a value.
"""

import csv
import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

ARTICLES, INTERACTIONS = "shared_articles.csv", "users_interactions.csv"
#: The files this repository documents, as downloaded on 2026-12-23.
FILE_HASHES = {
    ARTICLES: "5d006115986794aa16b29d77e025c1b456c9ed74f8b897da48bb3d2335f16e3a",
    INTERACTIONS: "41e39ec53570c18aad1eb347eb3225237d58665811b5d23fa3d24cc81ea7862f",
}
COLUMNS = {
    ARTICLES: (
        "timestamp",
        "eventType",
        "contentId",
        "authorPersonId",
        "authorSessionId",
        "authorUserAgent",
        "authorRegion",
        "authorCountry",
        "contentType",
        "url",
        "title",
        "text",
        "lang",
    ),
    INTERACTIONS: (
        "timestamp",
        "eventType",
        "contentId",
        "personId",
        "sessionId",
        "userAgent",
        "userRegion",
        "userCountry",
    ),
}
SHARED, REMOVED = "CONTENT SHARED", "CONTENT REMOVED"
VIEW, COMMENT = "VIEW", "COMMENT CREATED"
EVENTS = frozenset({VIEW, COMMENT, "LIKE", "BOOKMARK", "FOLLOW"})
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_FIELD_CHARS = 1_000_000


class DatasetError(Exception):
    """The files are not the documented ones; the message is safe to show."""


@dataclass(frozen=True)
class SharedArticle:
    article_id: str
    shared_at: int
    title: str
    text: str


@dataclass(frozen=True)
class Interaction:
    reader_id: str
    article_id: str
    event: str
    at: int


@dataclass(frozen=True)
class Deskdrop:
    """One language: its articles that were never removed, and what readers did with them."""

    articles: tuple[SharedArticle, ...]
    interactions: tuple[Interaction, ...]


def file_hashes(directory: Path) -> dict[str, str]:
    hashes = {}
    for name in COLUMNS:
        path = directory / name
        if not path.is_file():
            raise DatasetError(f"{name} was not found in the given directory")
        if path.stat().st_size > MAX_FILE_BYTES:
            raise DatasetError(f"{name} is larger than {MAX_FILE_BYTES} bytes")
        with path.open("rb") as file:
            hashes[name] = hashlib.file_digest(file, "sha256").hexdigest()
    return hashes


def _rows(directory: Path, name: str) -> Iterator[tuple[int, dict[str, str]]]:
    previous = csv.field_size_limit(MAX_FIELD_CHARS)
    reader = None
    try:
        with (directory / name).open(encoding="utf-8", newline="") as file:
            reader = csv.reader(file, strict=True)
            if tuple(next(reader, ())) != COLUMNS[name]:
                raise DatasetError(f"{name} does not have the documented columns")
            for values in reader:
                if len(values) != len(COLUMNS[name]):
                    raise DatasetError(f"{name}, line {reader.line_num}: wrong number of columns")
                yield reader.line_num, dict(zip(COLUMNS[name], values, strict=True))
    except csv.Error, UnicodeDecodeError:
        line = 0 if reader is None else reader.line_num
        raise DatasetError(f"{name}, line {line}: not a valid UTF-8 CSV file") from None
    finally:
        csv.field_size_limit(previous)


def _seconds(value: str, name: str, line: int) -> int:
    if not (value.isascii() and value.isdigit() and len(value) <= 10):
        raise DatasetError(f"{name}, line {line}: invalid timestamp")
    return int(value)


def read_deskdrop(
    directory: Path, language: str, *, expected: Mapping[str, str] = FILE_HASHES
) -> Deskdrop:
    """Check both files against `expected`, then read one language."""

    for name, found in file_hashes(directory).items():
        if found != expected[name]:
            raise DatasetError(f"{name} is not the documented file: its SHA-256 differs")

    shared: dict[str, SharedArticle] = {}
    removed = set()
    for line, row in _rows(directory, ARTICLES):
        article_id, at = row["contentId"], _seconds(row["timestamp"], ARTICLES, line)
        if row["eventType"] == REMOVED:
            removed.add(article_id)
        elif row["eventType"] != SHARED:
            raise DatasetError(f"{ARTICLES}, line {line}: unknown event type")
        elif row["lang"] == language:
            shared.setdefault(article_id, SharedArticle(article_id, at, row["title"], row["text"]))
    articles = {key: item for key, item in shared.items() if key not in removed}

    interactions = []
    for line, row in _rows(directory, INTERACTIONS):
        at = _seconds(row["timestamp"], INTERACTIONS, line)
        if row["eventType"] not in EVENTS:
            raise DatasetError(f"{INTERACTIONS}, line {line}: unknown event type")
        if row["contentId"] in articles:
            interactions.append(
                Interaction(row["personId"], row["contentId"], row["eventType"], at)
            )
    return Deskdrop(
        articles=tuple(sorted(articles.values(), key=lambda a: (a.shared_at, a.article_id))),
        interactions=tuple(
            sorted(interactions, key=lambda i: (i.at, i.reader_id, i.article_id, i.event))
        ),
    )
