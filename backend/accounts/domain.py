"""Account display-name rules without a dependency on Django."""

import unicodedata

_RESERVED_NAMES = frozenset(
    {
        "pulso",
        "pulso team",
        "moderator",
        "moderation",
        "admin",
        "administrator",
        "deleted",
        "deleted account",
        "removed",
    }
)


class InvalidDisplayName(ValueError):
    """An invalid display name; messages never include the input."""


def normalize_display_name(value: object) -> str:
    if not isinstance(value, str):
        raise InvalidDisplayName("Must be a string.")
    for letter in value:
        code = ord(letter)
        if (
            code <= 0x1F
            or 0x7F <= code <= 0x9F
            or 0x202A <= code <= 0x202E
            or 0x2066 <= code <= 0x2069
            or 0xD800 <= code <= 0xDFFF
            or code in {0x2028, 0x2029}
        ):
            raise InvalidDisplayName("Contains an unsupported character.")
    name = " ".join(unicodedata.normalize("NFC", value).split())
    if not 2 <= len(name) <= 40:
        raise InvalidDisplayName("Must contain between 2 and 40 characters.")
    if not any(letter.isalpha() or letter.isdigit() for letter in name):
        raise InvalidDisplayName("Must contain a letter or digit.")
    if name.casefold() in _RESERVED_NAMES:
        raise InvalidDisplayName("This display name is reserved.")
    return name
