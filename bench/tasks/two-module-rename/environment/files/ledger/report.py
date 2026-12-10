"""A one-line summary of a ledger."""

from ledger.totals import sum_entries


def summary(entries):
    """Say how many entries there are and what they add up to."""
    total = sum_entries(entries)
    return f"{len(entries)} entries, {total / 100:.2f} in all"
