"""Which numbers of a text were given, or follow from two that were."""

import pytest

from lamplighter.core.given_numbers import not_given

GIVEN = (
    "Sat 120 and Sun 95 came. We spent $1,240.50, of it 310 on food.",
    "The train is at 9:40 and lands at 11:05.",
)


@pytest.mark.parametrize(
    "text",
    [
        "120 came on Saturday and 95 on Sunday, 215 in all, 25 fewer.",
        "Food was 310 of 1240.5, which is 25%.",
        "The ride takes 85 minutes, or 1:25.",
        "Bring 3 cups and 10 plates.",
        "79.2% as many",
        "Nothing counted.",
    ],
)
def test_numbers_that_are_given_or_follow_from_two_are_not_named(text: str) -> None:
    assert not_given(text, GIVEN) == ()


@pytest.mark.parametrize(
    "line",
    [
        "Sales: Mon 137, Tue 411, Wed 238, Thu 125.",
        "week 1: 137, week 2: 411, week 3: 238, week 4: 125",
    ],
)
def test_the_sum_of_a_list_is_not_named(line: str) -> None:
    assert not_given("911 in all, 786 by Wednesday, 1,234 hoped for.", [line]) == (
        "1234",
    )


def test_what_only_looks_like_a_time_is_no_harm() -> None:
    every = " ".join(
        f"{hour}:{minute:02}" for hour in range(99) for minute in range(60)
    )
    given = ["1" * 5000 + ":1", "9:75", every]
    # From so many times almost any number of minutes could be worked out.
    assert not_given("At 26:10, or 1439 in all.", given) == ("1439",)


def test_a_whole_hour_is_the_same_with_its_minutes() -> None:
    assert not_given("At 7:00 or 8:00.", ["It starts at 7 PM."]) == ("8:00",)


def test_the_others_are_named_once_and_in_order() -> None:
    text = "In 1939 there were 1,300 guests, 121 on Saturday at 9:45, and 1300 again."
    assert not_given(text, GIVEN) == ("1939", "1300", "121", "9:45")


def test_many_numbers_explain_only_themselves() -> None:
    many = " ".join(str(number) for number in range(1_000, 1_200))
    assert not_given("1100 and 2300", [many]) == ("2300",)


def test_the_name_of_a_box_is_no_number() -> None:
    assert not_given('{"id": "b14", "text": "Rope for 38 euros"}', ["Rope"]) == ("38",)
