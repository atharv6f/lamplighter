"""Rounding prices to cents."""

from decimal import ROUND_HALF_UP, Decimal


def round_price(value):
    """Round a price, given as text, to cents."""
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
