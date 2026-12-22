"""Plain values written as TOML writes them, for a line of a file the owner may edit."""

import math

from lamplighter.ports.json_value import JsonValue


def toml_string(text: str) -> str:
    """Give the text as a TOML basic string.

    The quote, the backslash and each control character are escaped, and
    nothing else is changed, so the string reads back as exactly `text`.
    """
    escaped: list[str] = []
    for char in text:
        if char in ('"', "\\"):
            escaped.append(f"\\{char}")
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            escaped.append(f"\\u{ord(char):04X}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def toml_value(value: JsonValue) -> str | None:
    """Give a value of a job's key as TOML writes it, or None for a kind no job holds.

    A job holds text, whole numbers, numbers with a point, true or false,
    and lists of text.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value) if math.isfinite(value) else None
    if isinstance(value, str):
        return toml_string(value)
    if isinstance(value, list):
        texts = [item for item in value if isinstance(item, str)]
        if len(texts) != len(value):
            return None
        return "[" + ", ".join(toml_string(text) for text in texts) + "]"
    return None
