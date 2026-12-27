"""Finds the columns a page's script saves, where it writes them out by name.

It reads JavaScript only as far as that needs: brackets, texts in quotes, and
the names in one object. What it can't make out it leaves out, since a page is
told of a column only when it is wrong for sure.
"""

import re

_QUOTES = "\"'`"
_OPENS, _CLOSES = "([{", ")]}"
_NAME = re.compile(r"\s*(?:([A-Za-z_$][\w$]*)|\"([^\"\\]*)\"|'([^'\\]*)')\s*(?=[:,}])")


def saved_columns(script: str, start: int) -> tuple[str, ...]:
    """Give the names in the first object among the arguments of a call.

    `start` is a place inside the call's own brackets.
    """
    depth, at = 0, start
    while at < len(script):
        sign = script[at]
        if sign == "{" and depth == 0:
            return _names(script, at + 1)
        if sign in _QUOTES:
            at = _after_text(script, at)
            continue
        depth += (sign in _OPENS) - (sign in _CLOSES)
        if depth < 0:
            break
        at += 1
    return ()


def _names(script: str, start: int) -> tuple[str, ...]:
    names: list[str] = []
    depth, at, name_next = 0, start, True
    while at < len(script) and depth >= 0:
        if name_next and (found := _NAME.match(script, at)):
            names.append(found[1] or found[2] or found[3] or "")
            at = found.end()
        name_next = False
        sign = script[at]
        if sign in _QUOTES:
            at = _after_text(script, at)
            continue
        depth += (sign in _OPENS) - (sign in _CLOSES)
        name_next = sign == "," and depth == 0
        at += 1
    return tuple(names)


def _after_text(script: str, start: int) -> int:
    """Give the place after a text in quotes."""
    at = start + 1
    while at < len(script) and script[at] != script[start]:
        at += 2 if script[at] == "\\" else 1
    return at + 1
