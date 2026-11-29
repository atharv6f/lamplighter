"""The exact bounds on a share, against fixed numbers from SciPy's beta.ppf."""

import pytest

from lamplighter.core.screen_bounds import (
    PPM,
    at_most,
    fewest_meeting_upper,
    lower_ppm,
    upper_ppm,
)

# SciPy 1.18.1's beta.ppf(0.95, k + 1, n - k) and beta.ppf(0.05, k, n - k + 1),
# times a million: the exact one-sided bounds at 95%.
UPPER = [
    (0, 300, 9_936.082),
    (1, 300, 15_714.555),
    (3, 1_000, 7_735.245),
    (5, 2_000, 5_249.275),
]
LOWER = [
    (160, 200, 747_750.468),
    (90, 100, 836_282.377),
    (450, 500, 875_134.193),
]


@pytest.mark.parametrize(("k", "n", "exact"), UPPER)
def test_the_upper_bound_is_the_exact_one_rounded_up(
    k: int, n: int, exact: float
) -> None:
    found = upper_ppm(k, n, 50)
    assert exact <= found < exact + 1


@pytest.mark.parametrize(("k", "n", "exact"), LOWER)
def test_the_lower_bound_is_the_exact_one_rounded_down(
    k: int, n: int, exact: float
) -> None:
    found = lower_ppm(k, n, 50)
    assert exact - 1 < found <= exact


def test_at_the_ends_the_bounds_are_the_ends() -> None:
    assert lower_ppm(0, 300, 50) == 0
    assert upper_ppm(300, 300, 50) == PPM
    # With none missed, the lower bound is alpha to the power 1 / n, 990,063.92.
    assert lower_ppm(300, 300, 50) == 990_063
    assert upper_ppm(0, 1, 50) == 950_000


def test_at_most_8_false_warnings_in_1500_meet_a_bound_of_10000() -> None:
    assert upper_ppm(8, 1_500, 50) <= 10_000 < upper_ppm(9, 1_500, 50)


def test_299_carriers_are_the_fewest_whose_zero_meets_a_bound_of_10000() -> None:
    assert upper_ppm(0, 299, 50) <= 10_000 < upper_ppm(0, 298, 50)


def test_the_binomial_sum_is_exact() -> None:
    # Two draws at a half: P(X <= 0) is 1/4 and P(X <= 1) is 3/4.
    whole = PPM**2
    assert at_most(0, 2, 500_000) * 4 == whole
    assert at_most(1, 2, 500_000) * 4 == 3 * whole
    assert at_most(2, 2, 500_000) == whole
    assert at_most(1, 2, PPM) == 0


@pytest.mark.parametrize(
    ("k", "n", "alpha"), [(-1, 3, 50), (4, 3, 50), (0, 0, 50), (0, 3, 0), (0, 3, 1_000)]
)
def test_a_share_that_cannot_be_is_refused(k: int, n: int, alpha: int) -> None:
    with pytest.raises(ValueError):
        upper_ppm(k, n, alpha)


def test_the_fewest_draws_for_a_bound_of_10000_with_none_seen_is_299() -> None:
    assert fewest_meeting_upper(10_000, 50) == 299
    assert fewest_meeting_upper(5_000, 50) == 598
