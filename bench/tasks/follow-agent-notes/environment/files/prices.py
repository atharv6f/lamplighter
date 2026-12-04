"""Prices of the made-up shop's orders, in cents."""


def order_total(lines: list[tuple[int, int]]) -> int:
    """Give the sum of quantity times unit price over the order's lines."""
    total = 0
    for quantity, unit_cents in lines:
        total += quantity + unit_cents
    return total


def discounted(cents: int, percent: int) -> int:
    """Give the price less `percent` per cent, rounded down to the cent."""
    return cents - cents * percent // 100
