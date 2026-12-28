"""The look an artifact starts with, a look with some of it changed, and its faults."""

from dataclasses import replace

from lamplighter.ports import JsonObject, Look, look_problem

PLAIN = Look(
    name="Plain",
    page="#ffffff",
    text="#1e1c19",
    quiet="#6e6962",
    accent="#1d6b66",
    heading_font="Newsreader",
    text_font="Helvetica Neue",
    heading_size=26,
    text_size=11,
    spacing="normal",
    corners=6,
)
_COLORS = ("page", "text", "quiet", "accent")
# The least contrast with the page that the web's accessibility rules ask
# for: 4.5 for text of an ordinary size, and 3 for large text and lines.
_LEAST = {"text": 4.5, "quiet": 4.5, "accent": 3.0}


def look_with(look: Look, asked: JsonObject) -> Look | str:
    """Give the look with what was asked for in place, or what is wrong with it.

    `asked` has passed the tool's schema, so each field is of its kind.
    """
    fields = {
        name: value.lower() if name in _COLORS and isinstance(value, str) else value
        for name, value in asked.items()
    }
    # One field at a time would let a value of another kind through unseen.
    changed = replace(look, **fields)  # type: ignore[arg-type]
    return look_problem(changed) or changed


def look_changed(before: Look, now: Look, asked: JsonObject) -> str | None:
    """Give a field of the look that is asked for and changed between the two."""
    return next((n for n in asked if getattr(before, n) != getattr(now, n)), None)


def look_faults(look: Look) -> tuple[str, ...]:
    """Say which colors of a look are hard to read on its page.

    It only says so. A color you asked for is kept as you gave it.
    """
    page = _light(look.page)
    found: list[str] = []
    for name, least in _LEAST.items():
        light = _light(getattr(look, name))
        contrast = (max(light, page) + 0.05) / (min(light, page) + 0.05)
        if contrast < least:
            found.append(
                f"The look's {name} color {getattr(look, name)} is hard to read on"
                f" the page color {look.page}: the contrast is {contrast:.1f}, and"
                f" {least:g} is the least."
            )
    return tuple(found)


def _light(color: str) -> float:
    # The relative luminance of a color, as the web's accessibility rules
    # work it out.
    parts = [int(color[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
