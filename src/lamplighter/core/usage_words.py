"""How a cost and the use of the cache are written for a person to read. Pure."""

_MICROS_PER_DOLLAR = 1_000_000


def exact_dollars(micro_dollars: int) -> str:
    """Give a cost in dollars to the micro-dollar, as `$0.001234`.

    One call often costs less than a cent, so nothing is rounded away.
    """
    whole, part = divmod(micro_dollars, _MICROS_PER_DOLLAR)
    return f"${whole}.{part:06d}"


def cache_hit_rate(read: int, sent: int) -> str:
    """Give the share of the `sent` input tokens read from the cache.

    It is `none` when nothing was sent.
    """
    return f"{100 * read / sent:.1f}%" if sent else "none"
