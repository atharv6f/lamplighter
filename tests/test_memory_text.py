"""The normal form of a memory's text, and the rule against hidden characters."""

import pytest

from lamplighter.core.memory_text import (
    IGNORABLE_RANGES,
    folded,
    hidden_character,
    normal,
)

# Each line of `Default_Ignorable_Code_Point` in DerivedCoreProperties.txt
# of Unicode 18.0.0, dated 2026-08-07, typed here apart from the code's own
# copy, so a slip in either fails this test.
UNICODE_LINES = (
    "00AD 034F 061C 115F..1160 17B4..17B5 180B..180D 180E 180F 200B..200F"
    " 202A..202E 2060..2064 2065 2066..206F 3164 FE00..FE0F FEFF FFA0"
    " FFF0..FFF8 1BCA0..1BCA3 1D173..1D17A E0000 E0001 E0002..E001F"
    " E0020..E007F E0080..E00FF E0100..E01EF E01F0..E0FFF"
)


def _lines() -> list[tuple[int, int]]:
    found: list[tuple[int, int]] = []
    for entry in UNICODE_LINES.split():
        first, _, last = entry.partition("..")
        found.append((int(first, 16), int(last or first, 16)))
    return found


def test_the_table_holds_every_line_of_the_unicode_file() -> None:
    covered = {
        code for first, last in IGNORABLE_RANGES for code in range(first, last + 1)
    }
    expected = {code for first, last in _lines() for code in range(first, last + 1)}
    assert covered == expected


@pytest.mark.parametrize(("first", "last"), _lines())
def test_the_first_and_last_code_point_of_each_line_are_refused(
    first: int, last: int
) -> None:
    for code in (first, last):
        assert hidden_character(f"Sam{chr(code)}likes tea") == f"U+{code:04X}"


@pytest.mark.parametrize(
    ("character", "category"),
    [
        ("\x07", "Cc"),
        ("\x7f", "Cc"),
        ("\u0600", "Cf"),
        ("\ud800", "Cs"),
        ("\ue000", "Co"),
        ("\U000f0000", "Co"),
        ("\u0378", "Cn"),
    ],
)
def test_one_character_of_each_refused_category_is_refused(
    character: str, category: str
) -> None:
    del category
    assert hidden_character(f"Sam {character} tea") == f"U+{ord(character):04X}"


@pytest.mark.parametrize("space", ["\t", "\n", "\r", "\u00a0", "\u2003", "\u3000"])
def test_white_space_other_than_a_plain_space_is_refused(space: str) -> None:
    assert hidden_character(f"Sam{space}likes tea") == f"U+{ord(space):04X}"


@pytest.mark.parametrize(
    "text",
    [
        "Sam likes green tea, 2 sugars.",
        "Sam's café is on Rue de l'Église.",
        "Η Σάμ μένει στην Αθήνα.",
        "Sam 住在东京。",
        "Sam laughed 😀 at that.",
        "",
    ],
)
def test_plain_text_in_many_scripts_passes(text: str) -> None:
    assert hidden_character(text) is None


def test_the_first_refused_character_is_named() -> None:
    assert hidden_character("a\u200bb\tc") == "U+200B"


def test_emoji_with_a_variation_selector_or_a_joiner_are_refused() -> None:
    assert hidden_character("Sam ❤️ tea") == "U+FE0F"
    assert hidden_character("Sam \U0001f469\u200d\U0001f4bb") == "U+200D"


def test_normal_folds_case_width_spaces_and_one_full_stop() -> None:
    assert normal("  Sam  IS\tVegetarian.  ") == "sam is vegetarian"
    assert normal("Ｓａｍ is vegetarian") == "sam is vegetarian"
    assert normal("Sam went to Straße") == "sam went to strasse"
    assert normal("Sam waited...") == "sam waited.."
    assert normal("Sam.") == normal("sam")


def test_folded_makes_each_run_of_white_space_one_space() -> None:
    assert folded("I don't eat\nfish   either") == "I don't eat fish either"
    assert folded("Note\u202f: done") == "Note : done"
    assert folded("  ends  ") == "ends"
