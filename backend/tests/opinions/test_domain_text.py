import pytest

from opinions.domain.text import InvalidDiscussionText, normalize_discussion_text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("A", "A"),
        ("é" * 500, "é" * 500),
        ("x\n" * 20 + "x", "x\n" * 20 + "x"),
        ("  Dinho 👩\u200d💻  ", "Dinho 👩\u200d💻"),
        (" \u200eשלום ", "\u200eשלום"),
        ("\r\nA\r\nB\rC\n", "A\nB\nC"),
        (" Cafe\u0301 ", "Café"),
    ],
)
def test_normalizes_text(value, expected):
    assert normalize_discussion_text(value) == expected


@pytest.mark.parametrize(
    "value",
    [None, 1, [], {}, "", " \n ", "a" * 501, "x\n" * 21 + "x"]
    + [
        chr(code) + "a"
        for code in (0, 9, 31, 127, 128, 159, 0x202A, 0x202E, 0x2066, 0x2069, 0xD800, 0xDFFF)
    ],
)
def test_rejects_invalid_text(value):
    with pytest.raises(InvalidDiscussionText) as exc:
        normalize_discussion_text(value)
    assert len(str(exc.value)) < 100
