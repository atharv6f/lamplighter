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


def test_only_a_move_toward_the_paid_model_sends_more_off_this_mac() -> None:
    assert sends_more_off_this_mac("this_mac_only", "this_mac_first")
    assert sends_more_off_this_mac("this_mac_first", "paid_only")
    assert not sends_more_off_this_mac("paid_only", "this_mac_first")
    assert not sends_more_off_this_mac("this_mac_first", "this_mac_first")
