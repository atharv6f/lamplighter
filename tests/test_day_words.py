"""The days a text names, and what is wrong with them."""

from datetime import date

import pytest

from lamplighter.core.day_words import (
    days_dated,
    days_from_nowhere,
    days_named,
    wrong_soon,
    wrong_weekdays,
)

# A Wednesday.
TODAY = date(2026, 12, 30)


@pytest.mark.parametrize(
    "text",
    [
        "Friday 15 January",
        "Friday, 15 January",
        "Friday the 15th of January",
        "Friday, January 15th",
        "Fri 15 Jan, at three",
        "Friday 15 January 2027",
        # Two weeks ago.
        "Tuesday 15 December",
        "no day at all, and 15 January",
        "Friday 31 February",
        "the May 5 papers",
    ],
)
def test_a_date_with_its_own_weekday_is_right(text: str) -> None:
    assert wrong_weekdays(text, TODAY) == ()


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Moved to Thursday 15 January.", "Thursday 15 January is a Friday"),
        ("On Tue, Jan 4 2027", "Tue, Jan 4 2027 is a Monday"),
    ],
)
def test_a_date_with_another_weekday_is_named_with_its_own(
    text: str, line: str
) -> None:
    assert wrong_weekdays(text, TODAY) == (line,)


def test_a_date_with_no_year_is_not_taken_for_one_two_years_off() -> None:
    # 15 January 2026 was a Thursday, and is the near one in June of that year.
    assert wrong_weekdays("Thursday 15 January", date(2026, 6, 1)) == ()
    assert wrong_weekdays("Friday 15 January", date(2026, 6, 1)) == (
        "Friday 15 January is a Thursday",
    )
    # 1 June 2028 is a Thursday, and is not near.
    assert wrong_weekdays("Thursday 1 June", date(2026, 6, 2)) == (
        "Thursday 1 June is a Monday",
    )


@pytest.mark.parametrize(
    "text",
    [
        "Today, Wednesday 30 December at 10:00",
        "tomorrow (Thu) at noon",
        "Tomorrow, 31 December",
        # Three days to choose from.
        "today, Friday or Saturday",
        "I'm in today. 4 January is free too.",
    ],
)
def test_today_beside_its_own_day_is_right(text: str) -> None:
    assert wrong_soon(text, TODAY) == ()


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Today, Thursday 31 December", "Today is Wednesday 30 December"),
        ("tomorrow, January 1st", "Tomorrow is Thursday 31 December"),
        ("Tomorrow (Fri), morning", "Tomorrow is Thursday 31 December"),
    ],
)
def test_today_beside_another_day_is_named_with_its_own(text: str, line: str) -> None:
    assert wrong_soon(text, TODAY) == (line,)


def test_short_days_count_only_with_a_large_letter() -> None:
    assert days_named("We sat in the sun and wed.") == frozenset()
    assert days_named("Sat, Sun. and Wed") == {5, 6, 2}
    assert days_named("fridays and MONDAY") == {4, 0}
    assert days_named("Sunset over Monaco with Wedgwood") == frozenset()


def test_the_dates_of_a_text_stand_for_their_weekdays() -> None:
    assert days_dated('{"start": "2027-01-15T19:00:00"}', TODAY) == {4}
    assert days_dated("15 January 2027 and 2027-13-45", TODAY) == {4}


def test_a_day_no_source_holds_is_from_nowhere() -> None:
    told = "See you on Friday, or Monday."
    assert days_from_nowhere(told, ("lunch on Mon", "2027-01-15"), TODAY) == ()
    assert days_from_nowhere(told, ("lunch on Mon",), TODAY) == ("Friday",)
    assert days_from_nowhere(told, (), TODAY) == ("Monday", "Friday")
    # Today and tomorrow need no source.
    assert days_from_nowhere("Wednesday or Thursday", (), TODAY) == ()
