"""A tiny fictional dataset in the format of CI&T Deskdrop (#139).

Every article, reader and interaction is made up. Readers follow one subject,
so the deterministic test vectors give affinity something to find.
"""

import csv
import random
from datetime import UTC, datetime
from pathlib import Path

from recommendation.training.deskdrop import ARTICLES, COLUMNS, INTERACTIONS, file_hashes

SUBJECTS = {
    "en": (
        "garden soil seeds compost roses pruning watering beds tulips greenhouse",
        "sailing harbour keel tide mast rigging regatta anchor compass mooring",
        "pottery kiln glaze clay wheel vase firing slip ceramic studio",
    ),
    "pt": (
        "jardim terra sementes adubo rosas poda rega canteiro tulipas estufa",
        "vela porto quilha mastro regata bússola âncora cais vento casco",
    ),
}
START = int(datetime(2016, 9, 1, tzinfo=UTC).timestamp())
HOUR = 3600
ARTICLES_OF_A_LANGUAGE = 400
HOURS_BETWEEN = 6
READERS = 24
#: These must never leave the parser.
PRIVATE = ("SESSION-PRIVATE", "AGENT-PRIVATE", "REGION-PRIVATE", "COUNTRY-PRIVATE")


def write_csv(directory: Path, name: str, rows) -> None:
    with (directory / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS[name])
        writer.writeheader()
        writer.writerows(rows)


def article_row(article_id, at, *, lang="en", title="A title", text="A text", event=None):
    return {
        "timestamp": at,
        "eventType": event or "CONTENT SHARED",
        "contentId": article_id,
        "authorPersonId": "AUTHOR-PRIVATE",
        "authorSessionId": PRIVATE[0],
        "authorUserAgent": PRIVATE[1],
        "authorRegion": PRIVATE[2],
        "authorCountry": PRIVATE[3],
        "contentType": "HTML",
        "url": f"https://example.test/{article_id}",
        "title": title,
        "text": text,
        "lang": lang,
    }


def interaction_row(reader, article_id, at, event="VIEW"):
    return {
        "timestamp": at,
        "eventType": event,
        "contentId": article_id,
        "personId": reader,
        "sessionId": PRIVATE[0],
        "userAgent": PRIVATE[1],
        "userRegion": PRIVATE[2],
        "userCountry": PRIVATE[3],
    }


def write_sample(directory: Path) -> dict[str, str]:
    """Write both files and return their hashes."""

    source = random.Random(139)
    articles, shared = [], {"en": [], "pt": []}
    for number in range(ARTICLES_OF_A_LANGUAGE):
        for lang, subjects in SUBJECTS.items():
            subject = number % len(subjects)
            words = subjects[subject].split()
            article_id, at = f"{lang}-{number}", START + number * HOURS_BETWEEN * HOUR
            title = " ".join(source.sample(words, 4))
            text = " ".join(source.choices(words, k=30))
            articles.append(article_row(article_id, at, lang=lang, title=title, text=text))
            shared[lang].append((article_id, at, subject))
    # Removed later, so it never counts, not even before the removal.
    articles.append(
        article_row("en-0", START + 90 * 24 * HOUR, event="CONTENT REMOVED", title="", text="")
    )
    interactions = []
    for number in range(READERS):
        reader = f"reader-{number}"
        for lang, items in shared.items():
            follows = number % len(SUBJECTS[lang])
            for article_id, at, subject in items:
                if source.random() < (0.25 if subject == follows else 0.03):
                    moment = at + source.randrange(1, 90) * HOUR
                    interactions.append(interaction_row(reader, article_id, moment))
                    if source.random() < 0.3:
                        event = source.choice(("LIKE", "BOOKMARK", "FOLLOW", "COMMENT CREATED"))
                        interactions.append(interaction_row(reader, article_id, moment + 60, event))
    source.shuffle(interactions)
    write_csv(directory, ARTICLES, articles)
    write_csv(directory, INTERACTIONS, interactions)
    return file_hashes(directory)
