"""Lightweight, dependency-free checks of the Opinion Core examples."""

import json
import re
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENUMS = {
    "position": {"SUPPORT", "OPPOSE", "PARTIAL", "UNDECIDED"},
    "state": {"PUBLISHED", "REMOVED", "DELETED", "NONE", "UNAVAILABLE"},
    "ordering": {"opinion_created_desc_v1", "reply_created_asc_v1"},
}
IDS = {"id", "story_id", "opinion_id", "reply_id"}


def shared(value):
    if isinstance(value, dict):
        return {key: shared(item) for key, item in value.items() if key != "viewer"}
    if isinstance(value, list):
        return [shared(item) for item in value]
    return value


def validate(value, *, private_account=False):
    if isinstance(value, list):
        for item in value:
            validate(item, private_account=private_account)
    if isinstance(value, dict):
        assert not value.keys() & {"percentages", "position_counts", "perspective", "rank"}
        if not private_account:
            assert "username" not in value
        for key, item in value.items():
            if key in IDS:
                assert isinstance(item, str) and re.fullmatch(r"[1-9][0-9]*", item)
                assert int(item) <= 9223372036854775807
            if key.endswith("_at") and item is not None:
                assert item.endswith("Z") and datetime.fromisoformat(item).utcoffset() is not None
            if key in ENUMS and item is not None:
                assert item in ENUMS[key]
            if key.endswith(("_url", "_href")):
                assert item.startswith("/") and not item.startswith("//")
            validate(item, private_account=private_account)


def main():
    files = {path.stem: json.loads(path.read_text()) for path in HERE.glob("*.json")}
    assert len(files) == 12
    for name, data in files.items():
        validate(data, private_account=name == "me")
    page = files["opinion-page"]
    viewer_b = files["opinion-page-viewer-b"]
    assert page != viewer_b and shared(page) == shared(viewer_b)
    for item in page["results"]:
        if item["state"] != "PUBLISHED":
            assert all(
                item[key] is None
                for key in ("author", "position", "body", "revision", "represents_count")
            )
    assert any(item["viewer"]["represents_me_outdated"] for item in page["results"])
    print(f"{len(files)} valid examples; shared payloads identical and tombstones checked.")


if __name__ == "__main__":
    main()
