"""Every character a reader could not see is shown as its code point."""

import pytest

from lamplighter.ports import visible_text, visible_within

NOTE = "[cut]"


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


def test_a_shown_text_within_its_bytes_is_kept_whole() -> None:
    # "a⟨U+200B⟩b" is 14 UTF-8 bytes: each angle bracket is 3.
    assert visible_within("a\u200bb", 14, NOTE) == "a⟨U+200B⟩b"


def test_a_shown_text_past_its_bytes_is_cut_and_ends_with_the_note() -> None:
    cut = visible_within("abcdefgh\u200b", 9, NOTE)
    assert cut == "abcd" + NOTE
    assert len(cut.encode("utf-8")) <= 9


@pytest.mark.parametrize("room", range(13))
def test_a_cut_inside_a_shown_code_point_drops_all_of_it(room: int) -> None:
    # A shown zero-width space is 12 bytes. Each room after "x" short of
    # all 12 keeps "x" alone, never a part of the shown code point.
    cut = visible_within("x\u200b" + "y" * 10, 1 + room + len(NOTE), NOTE)
    assert cut == ("x⟨U+200B⟩" if room == 12 else "x") + NOTE


def test_a_cut_inside_a_character_of_several_bytes_drops_all_of_it() -> None:
    # "é" is 2 bytes, so 2 bytes of room keep "a" and half of it.
    assert visible_within("aé\u200b", 2 + len(NOTE), NOTE) == "a" + NOTE
