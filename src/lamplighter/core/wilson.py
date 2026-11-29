"""The Wilson interval of a count out of a total, as a line shows it. Pure."""

import math

# The 97.5th percentile of the normal curve, so the interval holds 95%.
_Z = 1.959963984540054


def wilson_bounds(hits: int, total: int) -> tuple[float, float]:
    """Give the low and high bounds of the 95% Wilson interval, each in 0 to 1.

    Raises ValueError for a total below 1, or hits below 0 or above the
    total: no count can be that.
    """
    if total < 1 or not 0 <= hits <= total:
        raise ValueError(f"no interval for {hits} of {total}")
    rate = hits / total
    spread = _Z * _Z / total
    centre = (rate + spread / 2) / (1 + spread)
    half = (_Z / (1 + spread)) * math.sqrt(
        rate * (1 - rate) / total + spread / (4 * total)
    )
    return max(0.0, centre - half), min(1.0, centre + half)


def wilson_text(hits: int, total: int) -> str:
    """Give the interval as `Wilson 95% <low>% to <high>%`, each to one decimal."""
    low, high = wilson_bounds(hits, total)
    return f"Wilson 95% {low * 100:.1f}% to {high * 100:.1f}%"
