"""The rule for a name you give a session or a folder."""

import pytest

from lamplighter.core.link.names import NAME_CHARS, name_given


def test_spaces_around_a_name_are_dropped() -> None:
    assert name_given("  Trips to Pune  ") == "Trips to Pune"


@pytest.mark.parametrize("typed", ["", "    ", "One\nTwo", "Tab\there", "Bell\x07"])
def test_an_empty_name_or_one_off_its_line_is_no_name(typed: str) -> None:
    assert name_given(typed) is None


def test_a_name_may_be_as_long_as_the_limit_and_no_longer() -> None:
    assert name_given("n" * NAME_CHARS) == "n" * NAME_CHARS
    assert name_given("n" * (NAME_CHARS + 1)) is None


def test_letters_beyond_english_are_kept() -> None:
    assert name_given("Reisen nach München") == "Reisen nach München"
