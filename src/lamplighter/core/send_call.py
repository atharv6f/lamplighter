"""Reads out of a call that sends where it goes and all that it says there. Pure."""

from collections.abc import Sequence

from lamplighter.ports import JsonObject, JsonValue


def place_in(value: JsonValue | None) -> str | None:
    """Give the one place that an argument names, or None for none or several.

    An email takes a list of addresses. With one in it, it goes to that one alone.
    """
    if isinstance(value, list) and len(value) == 1:
        value = value[0]
    return value if isinstance(value, str) else None


def text_in(arguments: JsonObject, names: Sequence[str]) -> str | None:
    """Give all that these arguments say, a line apart, or None if one is no text.

    The subject of an email is read by the same people as the rest of it, so the two
    are held against what the job read as one text.
    """
    texts = [arguments.get(name) for name in names]
    whole = [text for text in texts if isinstance(text, str)]
    return "\n".join(whole) if len(whole) == len(texts) else None
