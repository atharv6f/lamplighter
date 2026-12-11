"""Which capabilities a link has built, and which of those it may list.

A capability is built when every one of its calls has a handler. It is
listed when it is built and every capability it needs first is listed too,
so the app never shows a screen whose ground is missing. Nothing else
decides what `link.hello` lists.
"""

from collections.abc import Collection, Mapping, Sequence


def built(calls_of: Mapping[str, Sequence[str]], answered: Collection[str]) -> set[str]:
    """Give the capabilities whose every call is in `answered`."""
    return {
        name
        for name, calls in calls_of.items()
        if all(call in answered for call in calls)
    }


def listed(
    needs_of: Mapping[str, Sequence[str]], built_ones: Collection[str]
) -> tuple[str, ...]:
    """Give the built capabilities whose every need is listed, in the table's order.

    A need is listed only if it is built and its own needs are listed, so a
    chain of needs is followed to its end whatever order the table has.
    """
    found: set[str] = set()
    growing = True
    while growing:
        more = {
            name
            for name in built_ones
            if name not in found and all(need in found for need in needs_of[name])
        }
        found |= more
        growing = bool(more)
    return tuple(name for name in needs_of if name in found)
