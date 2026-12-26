"""Lightweight, dependency-free checks of the Recommendation examples."""

import json
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
AREAS = (
    "WORLD_POLITICS",
    "WAR_CONFLICT",
    "CRIME_JUSTICE",
    "BUSINESS_ECONOMY",
    "TECHNOLOGY",
    "SCIENCE_ENVIRONMENT",
    "HEALTH",
    "CULTURE_SPORT",
)
REASONS = {
    "INTEREST_AREA",
    "SIMILAR_TO_SAVED",
    "SIMILAR_TO_DISCUSSED",
    "SIMILAR_TO_READ",
    "RECENT",
    "EXPLORATION",
}
BUCKETS = {"UNDER_10S", "FROM_10_TO_30S", "FROM_30_TO_120S", "OVER_120S"}
CARD_KEYS = {
    "id",
    "language",
    "created_at",
    "first_published_at",
    "last_published_at",
    "content_state",
    "synthesis_id",
    "synthesized_at",
    "title",
    "elements",
    "topics",
    "article_count",
    "source_count",
    "viewer",
    "recommendation",
}
PREFERENCE_KEYS = {"state", "areas", "notice_version", "notice_seen", "available_areas"}
EVENT_KEYS = {
    "event_id",
    "kind",
    "story_id",
    "reading_session_id",
    "duration_bucket",
    "article_id",
    "policy_version",
    "occurred_at",
}
IDS = {"id", "story_id", "article_id", "synthesis_id"}
# Ranking internals, and anything that says what a reader thinks or how long exactly they read.
FORBIDDEN_KEYS = {
    "affinity",
    "body",
    "duration_ms",
    "embedding",
    "opinion",
    "opinions",
    "participant_count",
    "perspective",
    "perspectives",
    "popularity",
    "pulse",
    "rank",
    "relevance",
    "score",
    "seconds",
    "similarity",
    "url",
    "user_id",
    "username",
    "vector",
    "weight",
}
# An element's `position` is its order in the card; a reader's position is one of these.
POSITION_VALUES = {"SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED"}
PAGES = ("for-you", "for-you-viewer-b", "for-you-no-signals", "for-you-last-page")
EXPECTED = {
    *PAGES,
    "preferences",
    "preferences-default",
    "preferences-paused",
    "dismissal",
    "reading-events",
    "errors",
    "recommendation-loop",
}


def facts(card):
    return {key: value for key, value in card.items() if key not in ("viewer", "recommendation")}


def validate(value):
    assert not (isinstance(value, str) and value in POSITION_VALUES), value
    if isinstance(value, list):
        for item in value:
            validate(item)
    if isinstance(value, dict):
        assert not value.keys() & FORBIDDEN_KEYS, value.keys() & FORBIDDEN_KEYS
        for key, item in value.items():
            if key in IDS and item is not None:
                assert isinstance(item, str) and re.fullmatch(r"[1-9][0-9]*", item), (key, item)
                assert int(item) <= 9223372036854775807
            if key.endswith("_at") and item is not None:
                assert item.endswith("Z") and datetime.fromisoformat(item).utcoffset() is not None
            validate(item)


def check_page(page):
    assert page.keys() == {"ordering", "personalized", "results", "next_cursor"}
    assert page["ordering"] == "for_you_v1"
    assert isinstance(page["personalized"], bool)
    ids = [card["id"] for card in page["results"]]
    assert len(ids) == len(set(ids)), "a Story appears once in a chain"
    for card in page["results"]:
        assert card.keys() == CARD_KEYS, card.keys() ^ CARD_KEYS
        assert card["content_state"] == "CURRENT"
        assert card["viewer"].keys() == {"bookmarked"}
        recommendation = card["recommendation"]
        # Without signals there is nothing to explain; with them every card has one reason.
        assert (recommendation is not None) == page["personalized"]
        if recommendation is None:
            continue
        assert recommendation.keys() == {"reason", "area"}
        assert recommendation["reason"] in REASONS, recommendation
        # The only area shown is one the reader chose, never a label of the Story.
        if recommendation["reason"] == "INTEREST_AREA":
            assert recommendation["area"] in AREAS, recommendation
        else:
            assert recommendation["area"] is None, recommendation
    if not page["personalized"]:
        order = [(card["created_at"], int(card["id"])) for card in page["results"]]
        assert order == sorted(order, reverse=True), "no signals means Latest order"


def check_same_facts(pages):
    seen = {}
    for page in pages:
        for card in page["results"]:
            assert seen.setdefault(card["id"], facts(card)) == facts(card), card["id"]


def check_areas(areas):
    assert len(areas) == len(set(areas)) and set(areas) <= set(AREAS), areas
    assert areas == sorted(areas, key=AREAS.index), "areas keep the fixed order"


def check_preferences(preferences):
    assert preferences.keys() == PREFERENCE_KEYS, preferences.keys() ^ PREFERENCE_KEYS
    assert preferences["state"] in {"ACTIVE", "PAUSED"}
    assert isinstance(preferences["notice_seen"], bool)
    assert isinstance(preferences["notice_version"], int) and preferences["notice_version"] >= 1
    assert tuple(preferences["available_areas"]) == AREAS
    check_areas(preferences["areas"])


def check_reading_events(exchange):
    events = exchange["request"]["events"]
    assert exchange["request"].keys() == {"events"} and 1 <= len(events) <= 20
    for event in events:
        assert event.keys() == EVENT_KEYS, event.keys() ^ EVENT_KEYS
        assert event["kind"] in {"STORY_OPENED", "STORY_READ", "SOURCE_OPENED"}
        if event["kind"] == "STORY_READ":
            assert event["duration_bucket"] in BUCKETS
        else:
            assert event["duration_bucket"] is None
        assert (event["article_id"] is not None) == (event["kind"] == "SOURCE_OPENED")
    results = exchange["response"]["results"]
    assert [item["event_id"] for item in results] == [item["event_id"] for item in events]
    for item in results:
        assert item["outcome"] in {"accepted", "duplicate", "rejected"}
        assert (item["code"] is not None) == (item["outcome"] == "rejected")


def check_loop(loop):
    """What the server answered in the acceptance loop (#142), with IDs and cursors renumbered."""

    reader, other = loop["reader"], loop["other"]
    reset = reader["after_reset"]
    for preferences in (
        loop["first_use"],
        reader["preferences"],
        reader["paused"],
        reset["preferences"],
        other["preferences"],
    ):
        check_preferences(preferences)
    pages = [*reader["pages"], reader["after_dismissal"], reset["page"], *other["pages"]]
    for page in pages:
        validate(page)
        check_page(page)
    check_same_facts(pages)
    for chain in (reader["pages"], other["pages"]):
        ids = [card["id"] for page in chain for card in page["results"]]
        assert len(ids) == len(set(ids)), "a Story appears once in a chain"
    assert all(page["personalized"] for page in reader["pages"])
    assert not any(page["personalized"] for page in (*other["pages"], reset["page"]))
    hidden = reader["dismissal"]["story_id"]
    assert hidden not in [card["id"] for card in reader["after_dismissal"]["results"]]


def check_errors(errors):
    codes = {(example["status"], example["body"]["code"]) for example in errors["examples"]}
    assert codes == {
        (400, "invalid_cursor"),
        (400, "validation_error"),
        (404, "story_not_found"),
        (409, "notice_required"),
        (409, "personalization_paused"),
        (410, "story_unavailable"),
    }


def main():
    files = {path.stem: json.loads(path.read_text()) for path in HERE.glob("*.json")}
    assert set(files) == EXPECTED, set(files) ^ EXPECTED
    for name, data in files.items():
        # The error envelope of the examples has its own `body` key.
        validate([item["body"] for item in data["examples"]] if name == "errors" else data)
    pages = [files[name] for name in PAGES]
    for page in pages:
        check_page(page)
    check_same_facts(pages)

    first, last = files["for-you"], files["for-you-last-page"]
    assert {card["recommendation"]["reason"] for card in first["results"]} == REASONS
    chain = [card["id"] for card in first["results"] + last["results"]]
    assert len(chain) == len(set(chain)), "a Story appears once in a chain"
    assert first["next_cursor"] and last["next_cursor"] is None
    assert not files["for-you-no-signals"]["personalized"]

    other = files["for-you-viewer-b"]
    ids, other_ids = ([card["id"] for card in page["results"]] for page in (first, other))
    common = set(ids) & set(other_ids)
    assert len(common) > 1
    assert [item for item in ids if item in common] != [
        item for item in other_ids if item in common
    ]

    update = files["preferences"]
    assert update.keys() == {"request", "response"}
    assert update["request"].keys() <= {"state", "areas", "notice_version"}
    for key in update["request"]:
        assert update["response"][key] == update["request"][key]
    for name in ("preferences-default", "preferences-paused"):
        check_preferences(files[name])
    check_preferences(update["response"])
    default, paused = files["preferences-default"], files["preferences-paused"]
    assert default["state"] == "ACTIVE" and not default["areas"] and not default["notice_seen"]
    assert paused["state"] == "PAUSED" and paused["areas"], "pausing keeps the chosen areas"

    dismissal = files["dismissal"]
    assert dismissal.keys() == {"story_id", "dismissed", "dismissed_at"} and dismissal["dismissed"]
    check_reading_events(files["reading-events"])
    check_errors(files["errors"])
    check_loop(files["recommendation-loop"])
    print(f"{len(files)} valid examples; equal Story facts across readers and reasons checked.")


if __name__ == "__main__":
    main()
