"""Normalize discussion text without any app or database dependencies."""

import unicodedata

MAX_DISCUSSION_TEXT = 500
MAX_LINE_BREAKS = 20


class InvalidDiscussionText(ValueError):
    """An input violates the discussion text contract."""


def normalize_discussion_text(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidDiscussionText("Expected a text string.")
    text = unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n"))
    for char in text:
        code = ord(char)
        if (
            (code < 32 and char != "\n")
            or 0x7F <= code <= 0x9F
            or 0x202A <= code <= 0x202E
            or 0x2066 <= code <= 0x2069
            or 0xD800 <= code <= 0xDFFF
        ):
            raise InvalidDiscussionText("The text contains a disallowed character.")
    text = text.strip()
    if not 1 <= len(text) <= MAX_DISCUSSION_TEXT:
        raise InvalidDiscussionText("The text must be between 1 and 500 characters.")
    if text.count("\n") > MAX_LINE_BREAKS:
        raise InvalidDiscussionText("The text must have at most 20 line breaks.")
    return text
