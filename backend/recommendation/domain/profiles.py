"""What a stored profile entry can stand for."""

from enum import StrEnum


class ProfileEntryKind(StrEnum):
    AREA = "AREA"
    SAVED = "SAVED"
    DISCUSSED = "DISCUSSED"
    READ = "READ"


STORY_KINDS = (ProfileEntryKind.SAVED, ProfileEntryKind.DISCUSSED, ProfileEntryKind.READ)
