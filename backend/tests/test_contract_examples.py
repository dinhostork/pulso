"""Run the dependency-free contract example checks in the backend suite, so CI covers them."""

import copy
import json
import runpy
from pathlib import Path

import pytest

CONTRACTS = Path(__file__).resolve().parents[2] / "docs" / "contracts"


def _check_module(name: str) -> dict:
    return runpy.run_path(str(CONTRACTS / name / "check.py"))


@pytest.mark.parametrize("name", ["opinion-core", "opinion-engine"])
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
