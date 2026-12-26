"""Works out what one model call cost."""

import dataclasses
from dataclasses import dataclass

from lamplighter.ports import Usage

_TOKENS_PER_PRICE = 1_000_000
# How a reply with no token counts at all is priced: as one whose server
# left out every count.
NO_COUNTS = Usage(input_uncached=None, cache_read=None, cache_write=None, output=None)


@dataclass(frozen=True, slots=True)
class Prices:
    """What one million tokens of each kind cost, in whole micro-dollars.

    A micro-dollar is a millionth of a dollar. Whole numbers keep every sum
    exact, which sums of small fractions in floating point are not.

    `cache_write` is the price of storing a token for five minutes, and
    `cache_write_hour` for an hour. A model with no price for the hour is
    never asked to keep anything that long.
    """

    input_uncached: int
    cache_read: int
    cache_write: int
    output: int
    cache_write_hour: int | None = None


def cost_micro_dollars(usage: Usage, prices: Prices) -> int | None:
    """Give the cost of one call in whole micro-dollars.

    What the provider says it charged is the cost, whatever the prices give:
    a price list may be out of date, and OpenRouter's price depends on which
    company answered.

    Without that, the answer is None when a count with a price above zero is
    missing. A missing count is not zero, so a cost that left it out would be
    too low and look exact. A kind of token whose price is zero adds nothing
    however many there were, so its count is not needed.
    """
    if usage.charged_micro_dollars is not None:
        return usage.charged_micro_dollars
    # The hour's tokens are already in the total at the price of five minutes,
    # so only the difference is added for them.
    hour_more = 0
    if usage.cache_write_hour and prices.cache_write:
        if prices.cache_write_hour is None:
            return None
        hour_more = prices.cache_write_hour - prices.cache_write
    priced = (
        (usage.input_uncached, prices.input_uncached),
        (usage.cache_read, prices.cache_read),
        (usage.cache_write, prices.cache_write),
        (usage.cache_write_hour, hour_more),
        (usage.output, prices.output),
    )
    total = 0
    for count, price in priced:
        if not price:
            continue
        if count is None:
            return None
        total += count * price
    # Rounded to the nearest micro-dollar, with a half going up.
    return (total + _TOKENS_PER_PRICE // 2) // _TOKENS_PER_PRICE


def cost_with_no_cache(usage: Usage, prices: Prices) -> int | None:
    """Give what the same call would have cost with every input token read new.

    What a call cost, taken from this, is what the provider's cache saved. It
    may be below zero for one call, since storing a token costs more than
    reading it once. None when a count is missing, but for the stored tokens
    of a model that charges nothing to store them.
    """
    # A provider that stores for free may give no count of it, and has those
    # tokens among the new ones.
    written = usage.cache_write
    if written is None and not prices.cache_write:
        written = 0
    counts = (usage.input_uncached, usage.cache_read, written)
    known = [count for count in counts if count is not None]
    if len(known) < len(counts):
        return None
    all_new = Usage(
        input_uncached=sum(known), cache_read=0, cache_write=0, output=usage.output
    )
    with_none = cost_micro_dollars(all_new, prices)
    if usage.charged_micro_dollars is None:
        return with_none
    # Taken from the charge, the price list's own cost would count its error as
    # a saving. So the saving is worked out by the list alone.
    listed = dataclasses.replace(usage, charged_micro_dollars=None)
    with_cache = cost_micro_dollars(listed, prices)
    if with_none is None or with_cache is None:
        return None
    return usage.charged_micro_dollars + with_none - with_cache
