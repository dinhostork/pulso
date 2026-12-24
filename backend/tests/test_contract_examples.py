"""Run the dependency-free contract example checks in the backend suite, so CI covers them."""

import copy
import json
import runpy
from pathlib import Path

import pytest

CONTRACTS = Path(__file__).resolve().parents[2] / "docs" / "contracts"


def _check_module(name: str) -> dict:
    return runpy.run_path(str(CONTRACTS / name / "check.py"))


@pytest.mark.parametrize("name", ["opinion-core", "opinion-engine", "recommendation"])
def test_contract_examples_are_valid(name, capsys):
    _check_module(name)["main"]()
    assert "valid examples" in capsys.readouterr().out


def _pulse() -> dict:
    return json.loads((CONTRACTS / "opinion-engine" / "pulse.json").read_text())


def _broken_percent_sum(pulse):
    pulse["distribution"][0]["percent"] += 1


def _percent_below_threshold(pulse):
    for entry in pulse["distribution"]:
        entry["count"] = 1
    pulse["participant_count"] = 4


def _unassigned_mismatch(pulse):
    pulse["perspectives"]["by_position"][0]["unassigned_count"] += 1


def _wrong_order(pulse):
    pulse["distribution"].reverse()


def _forbidden_key(pulse):
    pulse["perspectives"]["by_position"][0]["items"][0]["popularity"] = 3


def _small_perspective(pulse):
    pulse["perspectives"]["by_position"][0]["items"][0]["member_count"] = 2


@pytest.mark.parametrize(
    "mutate",
    [
        _broken_percent_sum,
        _percent_below_threshold,
        _unassigned_mismatch,
        _wrong_order,
        _forbidden_key,
        _small_perspective,
    ],
)
def test_opinion_engine_check_rejects_broken_pulse(mutate):
    module = _check_module("opinion-engine")
    pulse = copy.deepcopy(_pulse())
    mutate(pulse)
    with pytest.raises(AssertionError):
        module["validate"](pulse)
        module["check_pulse"](pulse)


def test_opinion_engine_shared_view_ignores_only_viewer_blocks():
    module = _check_module("opinion-engine")
    pulse = _pulse()
    other = copy.deepcopy(pulse)
    other["viewer"] = {"position": None, "perspective_id": None}
    assert module["shared"](pulse) == module["shared"](other)
    other["participant_count"] += 1
    assert module["shared"](pulse) != module["shared"](other)


def _recommendation(name: str):
    return json.loads((CONTRACTS / "recommendation" / f"{name}.json").read_text())


def _score_on_card(page):
    page["results"][0]["recommendation"]["score"] = 0.8


def _vector_on_card(page):
    page["results"][0]["vector"] = [0.1, 0.2]


def _position_as_reason(page):
    page["results"][0]["recommendation"]["reason"] = "SUPPORT"


def _opinion_text(page):
    page["results"][0]["viewer"]["body"] = "I agree with this."


def _unknown_reason(page):
    page["results"][0]["recommendation"]["reason"] = "TRENDING"


def _unknown_area(page):
    page["results"][0]["recommendation"]["area"] = "GOSSIP"


def _area_as_story_label(page):
    page["results"][1]["recommendation"]["area"] = "TECHNOLOGY"


def _repeated_story(page):
    page["results"].append(copy.deepcopy(page["results"][0]))


def _reason_without_signals(page):
    page["personalized"] = False


def _latest_ordering(page):
    page["ordering"] = "story_created_desc_v1"


@pytest.mark.parametrize(
    "mutate",
    [
        _score_on_card,
        _vector_on_card,
        _position_as_reason,
        _opinion_text,
        _unknown_reason,
        _unknown_area,
        _area_as_story_label,
        _repeated_story,
        _reason_without_signals,
        _latest_ordering,
    ],
)
def test_recommendation_check_rejects_broken_page(mutate):
    module = _check_module("recommendation")
    page = _recommendation("for-you")
    module["validate"](page)
    module["check_page"](page)
    mutate(page)
    with pytest.raises(AssertionError):
        module["validate"](page)
        module["check_page"](page)


def test_recommendation_check_rejects_a_story_that_differs_between_readers():
    module = _check_module("recommendation")
    page, other = _recommendation("for-you"), _recommendation("for-you-viewer-b")
    module["check_same_facts"]([page, other])
    other["results"][0]["title"] += " (edited)"
    with pytest.raises(AssertionError):
        module["check_same_facts"]([page, other])


def test_recommendation_check_rejects_no_signals_out_of_latest_order():
    module = _check_module("recommendation")
    page = _recommendation("for-you-no-signals")
    module["check_page"](page)
    page["results"].reverse()
    with pytest.raises(AssertionError):
        module["check_page"](page)


@pytest.mark.parametrize(
    "change",
    [
        {"seconds": 42},
        {"duration_bucket": "42"},
        {"duration_bucket": None},
        {"article_id": "9007199254745993"},
        {"url": "https://example.test/article"},
        {"user_id": "7"},
    ],
)
def test_recommendation_check_rejects_unbounded_reading_events(change):
    module = _check_module("recommendation")
    exchange = _recommendation("reading-events")
    module["check_reading_events"](exchange)
    read = next(item for item in exchange["request"]["events"] if item["kind"] == "STORY_READ")
    read.update(change)
    with pytest.raises(AssertionError):
        module["check_reading_events"](exchange)
