"""A ledger written out as lines of text."""

from ledger import totals


def as_lines(entries):
    """Give a line for each entry, then one for the total."""
    lines = [f"{name}: {amount / 100:.2f}" for name, amount in entries]
    lines.append(f"total: {totals.sum_entries(entries) / 100:.2f}")
    return lines
