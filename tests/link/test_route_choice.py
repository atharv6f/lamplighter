"""Which of the three choices your routes amount to."""

import pytest

from lamplighter.core.link.route_choice import route_choice, sends_more_off_this_mac
from lamplighter.ports.owner_records import RouteChoice

HERE = frozenset({"local", "local-small"})


@pytest.mark.parametrize(
    ("ladders", "choice"),
    [
        ([["local"]], "this_mac_only"),
        ([["local-small", "local"]], "this_mac_only"),
        ([["local", "frontier"]], "this_mac_first"),
        ([["local-small", "local", "frontier", "frontier-big"]], "this_mac_first"),
        ([["frontier"]], "paid_only"),
        ([["frontier"], ["frontier-big"]], "paid_only"),
    ],
)
def test_each_choice_is_read_from_the_ladders(
    ladders: list[list[str]], choice: RouteChoice
) -> None:
    assert route_choice(ladders, HERE) == choice


@pytest.mark.parametrize(
    "ladders",
    [
        [],
        [[]],
        # Off this Mac first, then back on it.
        [["frontier", "local"]],
        [["local", "frontier", "local-small"]],
        # Two routes that disagree.
        [["local"], ["frontier"]],
    ],
)
def test_routes_written_into_anything_else_are_no_choice(
    ladders: list[list[str]],
) -> None:
    assert route_choice(ladders, HERE) is None


def test_a_model_not_known_to_be_on_this_mac_counts_as_paid() -> None:
    assert (
        route_choice([["local", "new-one"]], frozenset({"local"})) == "this_mac_first"
    )


@pytest.mark.parametrize(
    ("before", "after", "more"),
    [
        (["local"], ["local", "frontier"], True),
        (["local", "frontier"], ["frontier"], True),
        (["local"], ["frontier", "local"], True),
        (["frontier"], ["local", "frontier"], False),
        (["local", "frontier"], ["local", "frontier-big"], False),
        # A backup after a start off this Mac adds nothing.
        (["frontier"], ["frontier", "local"], False),
        (["frontier", "local"], ["frontier"], False),
        (["frontier"], ["frontier-big", "frontier"], False),
    ],
)
def test_a_ladder_sends_more_when_it_starts_off_this_mac_or_first_leaves_it(
    before: list[str], after: list[str], more: bool
) -> None:
    assert sends_more_off_this_mac(before, after, HERE) is more
