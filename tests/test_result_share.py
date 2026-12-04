"""The results of one reply share one cap: small ones whole, the rest cut evenly."""

import pytest

from lamplighter.core.result_share import share_level


@pytest.mark.parametrize(
    ("sizes", "cap", "level"),
    [
        ((), 100, 100),
        ((120,), 100, 100),
        ((10, 20, 30), 100, 100),
        ((50, 50), 60, 30),
        ((10, 10, 1_000), 100, 80),
        ((1_000, 10, 10), 100, 80),
        ((10, 1_000, 1_000), 100, 45),
        ((30, 40, 1_000, 1_000), 100, 25),
    ],
)
def test_the_level_keeps_the_small_whole_and_cuts_the_rest_evenly(
    sizes: tuple[int, ...], cap: int, level: int
) -> None:
    assert share_level(sizes, cap) == level
    assert sum(min(size, level) for size in sizes) <= cap
