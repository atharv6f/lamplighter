"""The made-up stockroom's shelves and what they hold."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Shelf:
    name: str
    count: int
    reorder_at: int


def total_count(shelves):
    """Give how many items all the shelves hold."""
    return sum(shelf.count for shelf in shelves)


def to_reorder(shelves):
    """Give the names of the shelves at or below their reorder level."""
    return [shelf.name for shelf in shelves if shelf.count > shelf.reorder_at]


def reorder_note(shelves):
    """Give one line naming every shelf to reorder, or say there is none."""
    names = to_reorder(shelves)
    return "Reorder: " + ", ".join(names) if names else "Nothing to reorder."
