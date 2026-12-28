"""The cursor of a list that is paged by a row's own number."""

from lamplighter.ports.owner_link import Refusal, refusal

# A number this service gave has at most this many digits: a store's numbers
# fit in 64 bits.
_MOST_DIGITS = 19


def row_before(cursor: str | None) -> int | None | Refusal:
    """Give the number of the row a page starts before, or None for the first page."""
    if cursor is None:
        return None
    if not cursor.isdecimal() or not cursor.isascii() or len(cursor) > _MOST_DIGITS:
        return refusal("bad_request", "cursor: not one this service gave.")
    return int(cursor)
