"""The made-up till's sums, in cents."""


def total(prices):
    """Give the sum of the prices."""
    return sum(prices)


def change_due(paid, owed):
    """Give the change to hand back when `paid` covers `owed`."""
    if paid < owed:
        raise ValueError("not enough paid")
    return owed - paid
