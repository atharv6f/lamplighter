import dataclasses

import pytest

from lamplighter.core import Prices, cost_micro_dollars
from lamplighter.core.cost import cost_with_no_cache
from lamplighter.ports import Usage

PRICES = Prices(
    input_uncached=4_000_000,
    cache_read=200_000,
    cache_write=5_000_000,
    output=20_000_000,
)
USAGE = Usage(input_uncached=500, cache_read=38_000, cache_write=1_500, output=800)


def test_a_cost_is_each_count_times_its_own_price() -> None:
    # 2,000 + 7,600 + 7,500 + 16,000
    assert cost_micro_dollars(USAGE, PRICES) == 33_100


@pytest.mark.parametrize(
    ("field", "cost"),
    [
        ("input_uncached", 4),
        ("cache_read", 2),
        ("cache_write", 5),
        ("output", 20),
    ],
)
def test_each_count_is_charged_at_its_own_price(field: str, cost: int) -> None:
    nothing = Usage(input_uncached=0, cache_read=0, cache_write=0, output=0)
    # Ten tokens for the cache read, so its price is not lost to rounding.
    count = 10 if field == "cache_read" else 1
    assert cost_micro_dollars(nothing, PRICES) == 0
    usage = dataclasses.replace(nothing, **{field: count})
    assert cost_micro_dollars(usage, PRICES) == cost


@pytest.mark.parametrize(
    "field", ["input_uncached", "cache_read", "cache_write", "output"]
)
def test_a_missing_count_gives_no_cost_and_not_a_lower_one(field: str) -> None:
    usage = dataclasses.replace(USAGE, **{field: None})
    assert cost_micro_dollars(usage, PRICES) is None


@pytest.mark.parametrize(
    ("tokens", "cost"),
    [(1, 0), (2, 0), (3, 1), (7, 1), (8, 2), (12, 2), (13, 3)],
)
def test_a_cost_is_rounded_to_the_nearest_micro_dollar(tokens: int, cost: int) -> None:
    # A cache read costs a fifth of a micro-dollar for one token.
    usage = Usage(input_uncached=0, cache_read=tokens, cache_write=0, output=0)
    assert cost_micro_dollars(usage, PRICES) == cost


def test_exactly_half_a_micro_dollar_rounds_up() -> None:
    half_each = Prices(input_uncached=500_000, cache_read=0, cache_write=0, output=0)
    one = Usage(input_uncached=1, cache_read=0, cache_write=0, output=0)
    assert cost_micro_dollars(one, half_each) == 1
    assert (
        cost_micro_dollars(dataclasses.replace(one, input_uncached=3), half_each) == 2
    )


def test_a_very_large_cost_stays_exact() -> None:
    # Too large for a floating point number to hold to the last digit.
    count = 10**17 + 1
    huge = Usage(input_uncached=count, cache_read=0, cache_write=0, output=count)
    assert cost_micro_dollars(huge, PRICES) == 24 * count


def test_tokens_kept_an_hour_are_charged_at_the_hours_price() -> None:
    hour = dataclasses.replace(PRICES, cache_write_hour=8_000_000)
    # 1,000 of the 1,500 written tokens at $8 a million and not $5.
    usage = dataclasses.replace(USAGE, cache_write_hour=1_000)
    assert cost_micro_dollars(usage, hour) == 33_100 + 3_000
    assert cost_micro_dollars(USAGE, hour) == 33_100
    # With no price for the hour the cost is not known, and never a lower one.
    assert cost_micro_dollars(usage, PRICES) is None


def test_a_price_table_cannot_be_changed() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        PRICES.output = 0  # pyright: ignore[reportAttributeAccessIssue]


FREE = Prices(input_uncached=0, cache_read=0, cache_write=0, output=0)


@pytest.mark.parametrize(
    "field", ["input_uncached", "cache_read", "cache_write", "output"]
)
def test_a_missing_count_at_a_price_of_zero_still_gives_a_cost(field: str) -> None:
    # A model on this Mac whose server gives no split of the prompt.
    usage = dataclasses.replace(USAGE, **{field: None})
    assert cost_micro_dollars(usage, FREE) == 0


def test_a_missing_count_at_a_price_of_zero_leaves_the_others_charged() -> None:
    output_only = Prices(
        input_uncached=0, cache_read=0, cache_write=0, output=1_000_000
    )
    usage = Usage(input_uncached=None, cache_read=None, cache_write=None, output=7)
    assert cost_micro_dollars(usage, output_only) == 7


def test_with_no_cache_every_input_token_is_charged_as_new() -> None:
    # 40,000 input tokens at $4 a million, and the same 16,000 for the output.
    assert cost_with_no_cache(USAGE, PRICES) == 160_000 + 16_000
    # Those kept an hour are part of the written ones, and not counted twice.
    hour = dataclasses.replace(USAGE, cache_write_hour=1_000)
    assert cost_with_no_cache(hour, PRICES) == 176_000


@pytest.mark.parametrize(
    "field", ["input_uncached", "cache_read", "cache_write", "output"]
)
def test_with_a_count_missing_the_cost_with_no_cache_is_not_known(field: str) -> None:
    usage = dataclasses.replace(USAGE, **{field: None})
    assert cost_with_no_cache(usage, PRICES) is None


def test_a_model_that_stores_for_free_need_not_count_what_it_stored() -> None:
    prices = dataclasses.replace(PRICES, cache_write=0)
    usage = Usage(input_uncached=1_000, cache_read=9_000, cache_write=None, output=0)
    # All 10,000 input tokens at $4 a million.
    assert cost_with_no_cache(usage, prices) == 40_000
    counted = dataclasses.replace(usage, input_uncached=500, cache_write=500)
    assert cost_with_no_cache(counted, prices) == 40_000


def test_what_the_provider_charged_is_the_cost_whatever_the_prices_say() -> None:
    charged = dataclasses.replace(USAGE, charged_micro_dollars=50_000)
    assert cost_micro_dollars(charged, PRICES) == 50_000
    free = dataclasses.replace(USAGE, charged_micro_dollars=0)
    assert cost_micro_dollars(free, PRICES) == 0


def test_a_charge_apart_from_the_prices_is_no_saving_of_the_cache() -> None:
    # The cache saves 176,000 less 33,100 by the prices, whatever was charged.
    charged = dataclasses.replace(USAGE, charged_micro_dollars=50_000)
    assert cost_with_no_cache(charged, PRICES) == 50_000 + 142_900
    # A token kept an hour has no price here, so the saving is not known.
    unknown = dataclasses.replace(charged, cache_write_hour=1)
    assert cost_with_no_cache(unknown, PRICES) is None
