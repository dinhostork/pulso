"""States of the reader's personalization preference."""

from enum import StrEnum


class PreferenceState(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
