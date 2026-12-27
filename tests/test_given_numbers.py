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


def test_the_others_are_named_once_and_in_order() -> None:
    text = "In 1939 there were 1,300 guests, 121 on Saturday at 9:45, and 1300 again."
    assert not_given(text, GIVEN) == ("1939", "1300", "121", "9:45")


def test_many_numbers_explain_only_themselves() -> None:
    many = " ".join(str(number) for number in range(1_000, 1_200))
    assert not_given("1100 and 2300", [many]) == ("2300",)
