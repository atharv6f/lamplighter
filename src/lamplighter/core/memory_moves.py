"""The moves of a saved memory item from one status to another, as new items. Pure.

Every move sets `changed_at` and `reason`. A move to `replaced` also sets
`replaced_by`. The time is passed in: for a call it is the reply's, so a
rerun after a kill writes the same values and its compare-and-set finds
the item already moved.
"""

import dataclasses

from lamplighter.ports import MemoryItem


def retired(item: MemoryItem, by: str, at: str) -> MemoryItem:
    """Give `item` moved to `replaced`, by the item `by`."""
    return dataclasses.replace(
        item, status="replaced", replaced_by=by, changed_at=at, reason="replaced"
    )


def confirmed(item: MemoryItem, at: str) -> MemoryItem:
    """Give `item` marked as confirmed at `at`. Its status does not change."""
    return dataclasses.replace(item, confirmed_at=at)


def forgotten(item: MemoryItem, why: str, at: str) -> MemoryItem:
    """Give `item` moved to `forgotten`, with the reason given for it."""
    return dataclasses.replace(
        item, status="forgotten", changed_at=at, reason=f"forgotten: {why}"
    )
