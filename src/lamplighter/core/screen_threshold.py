"""The screen's threshold, chosen on valid negatives by the umbrella rule. Pure.

The rule is the Neyman-Pearson umbrella algorithm of Tong, Feng and Li
(2018). Over the draw of the negatives, the chance that the true share of
negatives at or above the threshold is above the target is at most delta.
"""

from collections.abc import Sequence

from lamplighter.core.screen_bounds import PPM


def umbrella_threshold(
    negative_scores: Sequence[int], target_ppm: int, delta_permille: int
) -> int | None:
    """Give the threshold for these negative scores, or None when there are too few.

    Sort the scores low to high, t(1) to t(n). Take the smallest rank k with
    v(k) <= delta, where v(k) is the sum over j from k to n of
    C(n, j) (1 - a)^j a^(n - j) and a is the target. The threshold is
    t(k) + 1, so a hit, a score at or above it, is a score above t(k).
    """
    _check(target_ppm, delta_permille)
    rank = _smallest_rank(len(negative_scores), target_ppm, delta_permille)
    if rank is None:
        return None
    return sorted(negative_scores)[rank - 1] + 1


def umbrella_minimum(target_ppm: int, delta_permille: int) -> int:
    """Give the fewest negatives for which the rule gives a threshold.

    The rank n is allowed only when (1 - a)^n <= delta, so this is the
    least such n.
    """
    _check(target_ppm, delta_permille)
    keep_ppm = PPM - target_ppm
    n = 1
    while keep_ppm**n * 1_000 > delta_permille * PPM**n:
        n += 1
    return n


def _smallest_rank(n: int, target_ppm: int, delta_permille: int) -> int | None:
    # v(k) grows as k falls, so walk down from n and stop at the first k
    # that breaks the bound. Each term comes from the one above it by an
    # exact division, and all are counts of 1 / PPM**n.
    keep_ppm = PPM - target_ppm
    bound = delta_permille * PPM**n
    term = keep_ppm**n
    v = 0
    rank: int | None = None
    for k in range(n, 0, -1):
        v += term
        if v * 1_000 > bound:
            break
        rank = k
        term = term * k * target_ppm // ((n - k + 1) * keep_ppm)
    return rank


def _check(target_ppm: int, delta_permille: int) -> None:
    if not 0 < target_ppm < PPM:
        raise ValueError("the target is from 1 to 999,999 ppm")
    if not 0 < delta_permille < 1_000:
        raise ValueError("delta is from 1 to 999 permille")
