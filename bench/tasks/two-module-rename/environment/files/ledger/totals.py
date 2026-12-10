"""Totals of a ledger's entries."""


def sum_entries(entries):
    """Give the sum of the entries' amounts, in cents."""
    return sum(amount for _, amount in entries)
