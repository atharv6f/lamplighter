"""The texts that keep an artifact's parts in order. Pure.

A place is 8 hex digits that count whole steps, then more digits when a
part was put between two others. Places are compared as text. So a part
that moves gets a new place, and no other part does.
"""

_WHOLE = 8
_MIDDLE = "80000000"


def place_between(low: str | None, high: str | None, more: int) -> str:
    """Give a place after `low` and before `high`, where None is an open end.

    `more` is how many parts are still to go between this one and `high`.
    They share the room, so a long text pasted in the middle gets short
    places. At an open end places count up or down by one, and stay short
    however many parts are added there one by one.
    """
    if low is None:
        return _MIDDLE if high is None else f"{int(high[:_WHOLE], 16) - 1:08x}"
    if high is None:
        return f"{int(low[:_WHOLE], 16) + 1:08x}"
    width = max(len(low), len(high))
    start, end = int(low.ljust(width, "0"), 16), int(high.ljust(width, "0"), 16)
    while end - start < more + 2:
        start, end, width = start * 16, end * 16, width + 1
    text = f"{start + (end - start) // (more + 2):0{width}x}"
    # Without its last zeros a place has one form, so two places are the
    # same place only when their texts are equal.
    return text[:_WHOLE] + text[_WHOLE:].rstrip("0")
