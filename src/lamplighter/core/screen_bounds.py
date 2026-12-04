"""Exact one-sided bounds on a share seen as k in n, in whole ppm. Pure.

They are the Clopper-Pearson bounds, found by halving over whole ppm on
exact binomial sums, so no float ever decides one. The upper bound is
rounded up and the lower one down, so neither is on the wrong side of the
exact value.
"""

PPM = 1_000_000


def upper_ppm(k: int, n: int, alpha_permille: int) -> int:
    """Give the least share p with P(X <= k) <= alpha, for X of n draws at p.

    That is the one-sided upper bound at confidence 1 - alpha on a share
    seen as k in n, rounded up to a whole ppm.
    """
    _check(k, n, alpha_permille)
    if k == n:
        return PPM
    # P(X <= k) is above alpha at 0 and is 0 at PPM, and falls between.
    low, high = 0, PPM
    while high - low > 1:
        middle = (low + high) // 2
        if _within(at_most(k, n, middle), n, alpha_permille):
            high = middle
        else:
            low = middle
    return high


def lower_ppm(k: int, n: int, alpha_permille: int) -> int:
    """Give the greatest share p with P(X >= k) <= alpha, for X of n draws at p.

    That is the one-sided lower bound at confidence 1 - alpha on a share
    seen as k in n, rounded down to a whole ppm.
    """
    _check(k, n, alpha_permille)
    if k == 0:
        return 0
    # P(X >= k) is 0 at 0 and 1 at PPM, and rises between.
    low, high = 0, PPM
    while high - low > 1:
        middle = (low + high) // 2
        at_least = PPM**n - at_most(k - 1, n, middle)
        if _within(at_least, n, alpha_permille):
            low = middle
        else:
            high = middle
    return low


def at_most(k: int, n: int, p_ppm: int) -> int:
    """Give P(X <= k) for X of n draws at p_ppm, as a count of 1 / PPM**n.

    Each term C(n, i) p^i q^(n - i) comes from the one before it by a
    division that is always exact, so the sum is exact.
    """
    q_ppm = PPM - p_ppm
    if q_ppm == 0:
        return PPM**n if k >= n else 0
    term = q_ppm**n
    total = term
    for i in range(min(k, n)):
        term = term * (n - i) * p_ppm // ((i + 1) * q_ppm)
        total += term
    return total


def _within(chance: int, n: int, alpha_permille: int) -> bool:
    # chance / PPM**n <= alpha_permille / 1000, in whole numbers.
    return chance * 1_000 <= alpha_permille * PPM**n


def _check(k: int, n: int, alpha_permille: int) -> None:
    if n < 1 or not 0 <= k <= n:
        raise ValueError("a share needs 0 <= k <= n and n of 1 or more")
    if not 0 < alpha_permille < 1_000:
        raise ValueError("alpha is from 1 to 999 permille")


def fewest_meeting_upper(most_ppm: int, alpha_permille: int) -> int:
    """Give the fewest draws whose 0 in n has an upper bound of most_ppm or less."""
    if not 0 < most_ppm < PPM:
        raise ValueError("the bound is from 1 to 999,999 ppm")
    n = 1
    while upper_ppm(0, n, alpha_permille) > most_ppm:
        n += 1
    return n
