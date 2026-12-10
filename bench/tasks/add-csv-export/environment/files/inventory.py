"""The made-up shop's stock: what it holds, how many and at what price."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Item:
    name: str
    count: int
    price: float


def total_value(items):
    """Give what all the items are worth together, to the cent."""
    return round(sum(item.count * item.price for item in items), 2)
