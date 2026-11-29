"""The share's exact test, against values worked out by hand."""

import math
from fractions import Fraction

from lamplighter.core import fisher_p_worse, millionths_up


def test_the_fewest_passes_possible_has_one_split_of_all() -> None:
    # Ten runs, five passes, and the candidate's five runs got none of
    # them: one split of C(10, 5) = 252.
    assert fisher_p_worse(0, 5, 5, 5) == Fraction(1, 252)


def test_the_tail_adds_every_split_as_low_or_lower() -> None:
    # Ten passes in twenty runs, two of them the candidate's: the splits
    # 0, 1 and 2, of C(20, 10) = 184,756.
    assert fisher_p_worse(2, 10, 8, 10) == Fraction(1 + 100 + 2025, 184_756)


def test_a_split_the_live_side_cannot_hold_adds_nothing() -> None:
    # Thirteen passes, and the live side has only ten runs: the candidate
    # has at least three, so only the split of exactly three is in the tail,
    # C(5, 3) of C(15, 13) = 105.
    assert fisher_p_worse(3, 5, 10, 10) == Fraction(10, 105)


def test_equal_sides_with_every_run_passing_are_not_worse() -> None:
    assert fisher_p_worse(20, 20, 20, 20) == 1


def test_millionths_round_up() -> None:
    assert millionths_up(Fraction(1, 3)) == 333_334
    assert millionths_up(Fraction(1, 20)) == 50_000
    assert millionths_up(Fraction(0)) == 0


def test_the_tests_size_at_twenty_against_eighty_is_under_its_level() -> None:
    # Both sides pass at the same rate, nine in ten. The size is how often
    # a candidate no worse is still called worse at 5%: the chance of each
    # pair of pass counts where the test says worse, added up. About 2.7%.
    def chance(passes: int, runs: int) -> Fraction:
        rate = Fraction(9, 10)
        return math.comb(runs, passes) * rate**passes * (1 - rate) ** (runs - passes)

    size = sum(
        (
            chance(mine, 20) * chance(live, 80)
            for mine in range(21)
            for live in range(81)
            if fisher_p_worse(mine, 20, live, 80) * 1000 <= 50
        ),
        Fraction(0),
    )
    assert Fraction(26, 1000) < size < Fraction(28, 1000)
