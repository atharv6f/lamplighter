"""The share's one-sided exact test: how likely a pass count this low is by chance."""

import math
from fractions import Fraction


def fisher_p_worse(
    candidate_passes: int, candidate_runs: int, live_passes: int, live_runs: int
) -> Fraction:
    """Give the chance that the candidate has at most its passes, given both sides.

    Fisher's exact test, one-sided: with the passes of both sides added
    up, the draw of which runs passed is hypergeometric, and this is the
    sum of the chances of every split that gives the candidate as few
    passes or fewer. Whole numbers keep it exact.
    """
    passes = candidate_passes + live_passes
    # A split that gives the live side more passes than runs has no ways:
    # `math.comb` is 0 when asked to choose more than there are.
    ways = sum(
        math.comb(candidate_runs, taken) * math.comb(live_runs, passes - taken)
        for taken in range(candidate_passes + 1)
    )
    return Fraction(ways, math.comb(candidate_runs + live_runs, passes))


def millionths_up(chance: Fraction) -> int:
    """Give a chance in millionths, rounded up.

    Rounded up, a printed value at or under the test's level always goes
    with a report that says worse.
    """
    return math.ceil(chance * 1_000_000)
