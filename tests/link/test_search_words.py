"""The words of a search, and the line a hit shows them in."""

from lamplighter.core.link.search_words import (
    BEFORE_CHARS,
    LINE_CHARS,
    line_around,
    words_of,
)


def test_words_are_folded_split_and_kept_once_in_order() -> None:
    assert words_of("  Trip  MÜNCHEN trip\tplan ") == ("trip", "münchen", "plan")


def test_spaces_alone_are_no_words() -> None:
    assert words_of(" \n\t ") == ()


def test_a_short_text_is_the_whole_line() -> None:
    line = line_around("Water the plants", "plants", "you")
    assert (line.text, line.cut, line.source) == ("Water the plants", False, "you")


def test_a_long_text_is_cut_around_the_first_word() -> None:
    text = "a" * 300 + " Lisbon " + "b" * 300
    line = line_around(text, "lisbon", "model")
    assert line.cut
    assert len(line.text) == LINE_CHARS
    assert line.text.index("Lisbon") == BEFORE_CHARS


def test_a_word_near_the_start_starts_the_line_there() -> None:
    text = "Lisbon " + "b" * 300
    line = line_around(text, "lisbon", "you")
    assert line.text.startswith("Lisbon") and line.cut


def test_a_word_near_the_end_cuts_the_line_at_its_start() -> None:
    text = "a" * 300 + " Lisbon"
    line = line_around(text, "lisbon", "you")
    assert line.text.endswith("Lisbon") and line.cut


def test_a_text_whose_folding_changes_its_length_starts_at_its_beginning() -> None:
    # "ß" folds to "ss", so places in the folded text are not the text's.
    text = "Straße " + "c" * 300 + " Lisbon"
    line = line_around(text, "lisbon", "you")
    assert line.text.startswith("Straße") and line.cut
