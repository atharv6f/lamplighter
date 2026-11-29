"""Every character a reader could not see is shown as its code point."""

import pytest

from lamplighter.ports import visible_text


def test_plain_text_tabs_newlines_and_spaces_stay_as_they_are() -> None:
    text = "def total(items):\n\treturn sum(items)  # café, 東京\n"
    assert visible_text(text) == text


@pytest.mark.parametrize(
    ("hidden", "shown"),
    [
        ("‮", "⟨U+202E⟩"),  # turns the text after it right to left
        ("​", "⟨U+200B⟩"),  # a space of no width
        (" ", "⟨U+00A0⟩"),  # a space that does not break
        (" ", "⟨U+2028⟩"),  # a line separator
        ("\x1b", "⟨U+001B⟩"),  # escape, which starts a terminal's codes
        ("", "⟨U+E000⟩"),  # private use
        ("͸", "⟨U+0378⟩"),  # no character yet
        ("\udcff", "⟨U+DCFF⟩"),  # a byte of a path that is not UTF-8
        ("ㅤ", "⟨U+3164⟩"),  # the Hangul filler, a letter that shows blank
        ("️", "⟨U+FE0F⟩"),  # a variation selector
        ("\U000e0041", "⟨U+E0041⟩"),  # a tag character
        ("͏", "⟨U+034F⟩"),  # a combining joiner
    ],
)
def test_a_hidden_character_is_shown_as_its_code_point(hidden: str, shown: str) -> None:
    assert visible_text(f"a{hidden}b") == f"a{shown}b"


def test_a_hidden_character_is_shown_and_not_taken_out() -> None:
    assert visible_text("test_​prices.py") == "test_⟨U+200B⟩prices.py"
