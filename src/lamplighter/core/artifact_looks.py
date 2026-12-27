"""The looks every artifact is offered, a look somewhat changed, and its faults."""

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
# Both typefaces are on every Mac and in every Word, so a file keeps them.
LETTER = Look(
    name="Letter",
    page="#fffdf8",
    text="#2a2723",
    quiet="#6b645a",
    accent="#8a3b2a",
    heading_font="Georgia",
    text_font="Georgia",
    heading_size=22,
    text_size=12,
    spacing="airy",
    corners=0,
)
REPORT = Look(
    name="Report",
    page="#ffffff",
    text="#1b2430",
    quiet="#5b6572",
    accent="#1f4e8c",
    heading_font="Arial",
    text_font="Arial",
    heading_size=24,
    text_size=10,
    spacing="tight",
    corners=2,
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

    It only says so, and changes no color. What becomes of the look is for the
    caller: a new artifact keeps it, and one that is there keeps its own.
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


def new_look_faults(before: Look, now: Look) -> tuple[str, ...]:
    """Say what is hard to read in a look that wasn't in the one before it."""
    known = look_faults(before)
    return tuple(fault for fault in look_faults(now) if fault not in known)


def _light(color: str) -> float:
    # The relative luminance of a color, as the web's accessibility rules
    # work it out.
    parts = [int(color[at : at + 2], 16) / 255 for at in (1, 3, 5)]
    red, green, blue = (
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
        for part in parts
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
