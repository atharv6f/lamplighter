"""The one rule for characters a reader cannot see, for every text a config holds.

A control character other than a tab or a line break, or a format character
such as a zero-width space or a mark that turns text right to left, shows
nothing on a screen, so an instruction can hide behind it. The settings
reader, the own folder's reader and the stored config's check all use
this rule, so a draft that is read is always one that can be stored.
"""

import unicodedata
from collections.abc import Mapping, Sequence
from typing import cast

# Characters a text may hold that Unicode counts as control characters.
_ALLOWED_CONTROLS = frozenset({"\t", "\n"})


def hidden_character(text: str) -> str | None:
    """Give the first hidden character of the text as `U+XXXX`, or None.

    A carriage return is let through only as the first half of a Windows
    line break. Alone, it sends a terminal back to the start of the line,
    so later text is shown over earlier text.
    """
    for place, character in enumerate(text):
        windows_break = character == "\r" and text[place + 1 : place + 2] == "\n"
        if _is_hidden(character) and not windows_break:
            return f"U+{ord(character):04X}"
    return None


def hidden_reason(found: str) -> str:
    """Say why a text with this hidden character is refused."""
    return (
        f"holds the character {found}: a text may hold no control character"
        " but a tab or a newline, and no format character"
    )


def hidden_in(value: object, where: str) -> str | None:
    """Give where in a value of plain data a hidden character is, and why, or None.

    The answer starts with the name of the key that holds the text, or
    `where` for a text outside any table.
    """
    if isinstance(value, str):
        found = hidden_character(value)
        return None if found is None else f"{where} {hidden_reason(found)}"
    if isinstance(value, Mapping):
        items = cast(Mapping[object, object], value).items()
        found = (hidden_in(item, str(key)) for key, item in items)
    elif isinstance(value, Sequence):
        found = (hidden_in(item, where) for item in cast(Sequence[object], value))
    else:
        return None
    return next((inner for inner in found if inner is not None), None)


def _is_hidden(character: str) -> bool:
    category = unicodedata.category(character)
    if category == "Cc":
        return character not in _ALLOWED_CONTROLS
    # A lone surrogate (Cs) cannot be written as UTF-8 at all.
    return category in ("Cf", "Cs")
