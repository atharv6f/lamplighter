"""The Wilson interval, against values worked out by hand from its formula."""

import pytest

from lamplighter.core import wilson_bounds, wilson_text


@pytest.mark.parametrize(
    ("hits", "total", "shown"),
    [
        (5, 5, "Wilson 95% 56.6% to 100.0%"),
        (0, 5, "Wilson 95% 0.0% to 43.4%"),
        (3, 10, "Wilson 95% 10.8% to 60.3%"),
        (1, 2, "Wilson 95% 9.5% to 90.5%"),
        (50, 100, "Wilson 95% 40.4% to 59.6%"),
    ],
)
def test_the_interval_is_shown_to_one_decimal(
    hits: int, total: int, shown: str
) -> None:
    assert wilson_text(hits, total) == shown


def test_the_bounds_stay_within_nothing_and_all() -> None:
    # Unkept, rounding would put these a hair above 1 and below 0.
    assert wilson_bounds(16, 16)[1] == 1.0
    assert wilson_bounds(0, 27)[0] == 0.0
    low, high = wilson_bounds(3, 10)
    assert low == pytest.approx(0.10779, abs=1e-5)
    assert high == pytest.approx(0.60322, abs=1e-5)


@pytest.mark.parametrize(("hits", "total"), [(0, 0), (-1, 5), (6, 5)])
def test_a_count_no_plant_can_give_raises(hits: int, total: int) -> None:
    with pytest.raises(ValueError, match="no interval"):
        wilson_bounds(hits, total)
