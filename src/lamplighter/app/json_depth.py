"""How deeply a parsed JSON or TOML value is nested, counted without recursion."""

from typing import cast


def deeper_than(value: object, most: int) -> bool:
    """Say whether the value holds lists and tables nested more than `most` deep.

    A text or a number is 0 deep, and `[]` or `{}` is 1. The walk keeps
    its own stack, so a value nested past Python's own limit is measured
    too, rather than raising RecursionError the way a recursive walk would.
    """
    waiting: list[tuple[object, int]] = [(value, 0)]
    while waiting:
        item, depth = waiting.pop()
        if isinstance(item, dict):
            inner = list(cast(dict[object, object], item).values())
        elif isinstance(item, list):
            inner = cast(list[object], item)
        else:
            continue
        if depth + 1 > most:
            return True
        waiting.extend((each, depth + 1) for each in inner)
    return False
