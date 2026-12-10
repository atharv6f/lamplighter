"""A made-up till receipt."""


def _cost(quantity, price):
    """Give what `quantity` items at `price` cents cost, in cents."""
    return quantity * price


def receipt(lines):
    """Give the receipt's text: a line for each item, then the total."""
    out = [
        f"{quantity} x {name}: {_cost(quantity, price) / 100:.2f}"
        for name, quantity, price in lines
    ]
    total = sum(_cost(quantity, price) for _, quantity, price in lines)
    out.append(f"Total: {total / 100:.2f}")
    return "\n".join(out)
