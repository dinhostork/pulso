"""Lightweight, dependency-free checks of the Opinion Engine examples."""

import json
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
POSITIONS = ("SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED")
ENUMS = {
    "position": set(POSITIONS),
    "state": {"PUBLISHED", "CURRENT", "UPDATING"},
    "label_kind": {"SYSTEM_KEY_TERMS"},
    "ordering": {"perspective_similarity_desc_v1"},
}
IDS = {"id", "story_id", "perspective_id"}
# Public blocks must not carry popularity, recency or personal ranking signals.
FORBIDDEN_KEYS = {"rank", "score", "popularity", "trending", "represents_total", "relevance"}
MIN_PARTICIPANTS = 10
EXPECTED = {
    "pulse",
    "pulse-small",
    "pulse-updating",
    "pulse-empty",
    "pulse-viewer-b",
    "perspective",
    "perspective-viewer-b",
    "perspective-members",
    "errors",
    "engine-loop",
}


def shared(value):
    if isinstance(value, dict):
        return {key: shared(item) for key, item in value.items() if key != "viewer"}
    if isinstance(value, list):
        return [shared(item) for item in value]
    return value


def validate(value):
    if isinstance(value, list):
        for item in value:
            validate(item)
    if isinstance(value, dict):
        assert not value.keys() & FORBIDDEN_KEYS, value.keys() & FORBIDDEN_KEYS
        assert "username" not in value
        for key, item in value.items():
            if key in IDS and item is not None:
                assert isinstance(item, str) and re.fullmatch(r"[1-9][0-9]*", item), (key, item)
                assert int(item) <= 9223372036854775807
            if key.endswith("_at") and item is not None:
                assert item.endswith("Z") and datetime.fromisoformat(item).utcoffset() is not None
            if key in ENUMS and item is not None:
                assert item in ENUMS[key], (key, item)
            validate(item)


def check_summary(item, position):
    assert item["position"] == position
    assert 0 <= len(item["label_terms"]) <= 4
    assert all(isinstance(term, str) and 0 < len(term) <= 40 for term in item["label_terms"])
    assert item["member_count"] >= 3
    representative = item.get("representative")
    if representative is not None:
        assert representative["state"] == "PUBLISHED"
        assert representative["position"] == position


def check_pulse(pulse):
    distribution = pulse["distribution"]
    assert tuple(entry["position"] for entry in distribution) == POSITIONS
    counts = [entry["count"] for entry in distribution]
    assert pulse["participant_count"] == sum(counts)
    assert pulse["percentages_shown"] == (sum(counts) >= MIN_PARTICIPANTS)
    percents = [entry["percent"] for entry in distribution]
    if pulse["percentages_shown"]:
        assert all(isinstance(value, int) for value in percents) and sum(percents) == 100
    else:
        assert all(value is None for value in percents)
    perspectives = pulse["perspectives"]
    by_position = perspectives["by_position"]
    assert tuple(entry["position"] for entry in by_position) == POSITIONS
    for entry, count in zip(by_position, counts, strict=True):
        for item in entry["items"]:
            check_summary(item, entry["position"])
        sizes = [item["member_count"] for item in entry["items"]]
        assert sizes == sorted(sizes, reverse=True)
        assert entry["more_count"] >= 0 and entry["unassigned_count"] >= 0
        if entry["more_count"] == 0:
            assert sum(sizes) + entry["unassigned_count"] == count
    if perspectives["state"] == "CURRENT" and pulse["participant_count"] > 0:
        assert perspectives["generated_at"] is not None


def check_perspective(perspective):
    check_summary(perspective, perspective["position"])
    # Fewer than stored, even none, while removed ones wait for a refresh.
    assert len(perspective["representatives"]) <= 3
    for opinion in perspective["representatives"]:
        assert opinion["state"] == "PUBLISHED" and opinion["position"] == perspective["position"]
    related = [perspective["counterpoint"], *perspective["counterpoint_of"]]
    for item in filter(None, related):
        assert "representative" not in item
        assert item["position"] != perspective["position"]
        assert "UNDECIDED" not in (item["position"], perspective["position"])
        check_summary(item, item["position"])
    assert len(perspective["counterpoint_of"]) <= 3
    ids = [item["id"] for item in filter(None, related)]
    assert len(ids) == len(set(ids)), "a related Perspective is listed once"


def main():
    files = {path.stem: json.loads(path.read_text()) for path in HERE.glob("*.json")}
    assert set(files) == EXPECTED, set(files) ^ EXPECTED
    for data in files.values():
        validate(data)
    for name in ("pulse", "pulse-small", "pulse-updating", "pulse-empty", "pulse-viewer-b"):
        check_pulse(files[name])
    assert files["pulse-small"]["participant_count"] < MIN_PARTICIPANTS
    assert files["pulse-updating"]["perspectives"]["state"] == "UPDATING"
    assert files["pulse-empty"]["participant_count"] == 0
    for name in ("perspective", "perspective-viewer-b"):
        check_perspective(files[name])
    for a, b in (("pulse", "pulse-viewer-b"), ("perspective", "perspective-viewer-b")):
        assert files[a] != files[b] and shared(files[a]) == shared(files[b]), (a, b)
    members = files["perspective-members"]
    assert all(
        item["state"] == "PUBLISHED" and item["position"] == files["perspective"]["position"]
        for item in members["results"]
    )
    for live in files["engine-loop"].values():
        check_pulse(live["pulse"])
        for name in live.keys() & {"perspective", "counterpoint"}:
            check_perspective(live[name])
    codes = {error["code"] for error in files["errors"]}
    assert codes == {"perspective_not_found", "perspective_changed", "generation_changed"}
    print(f"{len(files)} valid examples; shared payloads identical and Pulse arithmetic checked.")


if __name__ == "__main__":
    main()
