"""Text marked for the owner link: each character the contract's rule names is shown."""

import pytest

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import owner_records as records


def test_text_of_letters_marks_and_plain_spaces_has_nothing_unseen() -> None:
    assert marked("Tea at four, à la crème. 茶", "you") == records.MarkedText(
        text="Tea at four, à la crème. 茶", source="you", unseen=(), cut=False
    )


@pytest.mark.parametrize(
    ("character", "name"),
    [
        ("​", "ZERO WIDTH SPACE"),
        ("‮", "RIGHT-TO-LEFT OVERRIDE"),
        ("\x1b", "U+001B"),
        # White space other than the plain space.
        ("\n", "U+000A"),
        ("\t", "U+0009"),
        (" ", "NO-BREAK SPACE"),
        # A default-ignorable filler and a variation selector, which show
        # nothing though they are not format characters.
        ("ㅤ", "HANGUL FILLER"),
        ("️", "VARIATION SELECTOR-16"),
        # Private use, and a code point no character has yet.
        ("", "U+E000"),
        ("\U000e0fff", "U+E0FFF"),
    ],
)
def test_each_character_the_rule_names_is_marked_where_it_is(
    character: str, name: str
) -> None:
    text = f"ab{character}c{character}"
    found = marked(text, "outside")
    assert found.unseen == (
        records.Unseen(start=2, end=3, name=name),
        records.Unseen(start=4, end=5, name=name),
    )
    assert (found.text, found.source, found.cut) == (text, "outside", False)
