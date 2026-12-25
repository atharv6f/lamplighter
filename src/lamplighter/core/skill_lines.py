"""A skill's instructions with one line, or a few, changed. Pure.

Only whole lines are changed, so a question that shows the old line and the
new one shows all that a yes does.
"""

from collections.abc import Sequence
from dataclasses import dataclass

NOT_FOUND = (
    "Those lines are not in the skill, so nothing was changed. Load the skill and"
    " copy the line exactly."
)
PART_OF_A_LINE = (
    "That is only part of a line, so nothing was changed. Give the whole line as"
    " `old`, and the whole new line as `new`. The line is:\n{line}"
)
MORE_THAN_ONCE = (
    "Those lines are in the skill more than once, so nothing was changed. Give the"
    " line before them too, in both `old` and `new`."
)
SAME_ALREADY = "That is how the skill is already, so nothing was changed."
NOTHING_LEFT = (
    "That would leave the skill with no instructions, so nothing was changed. The"
    " person can remove a skill on the Skills page."
)


@dataclass(frozen=True, slots=True)
class NotChanged:
    """Why the lines can't be changed so. `quotes` says it holds a line of the skill."""

    why: str
    quotes: bool = False


def changed_body(body: str, old: str, new: str) -> str | NotChanged:
    """Give the instructions with the lines `old` replaced by `new`, or why not.

    An empty `old` adds `new` at the end, and an empty `new` takes the old
    lines out. Spaces at the end of a line don't count, since nobody sees them.
    """
    lines, new_lines = body.split("\n"), _lines(new)
    if not old.strip():
        kept = body.rstrip()
        after = "\n".join([*([kept] if kept else []), *new_lines, ""])
        return after if new_lines else NotChanged(SAME_ALREADY)
    old_lines = _lines(old)
    places = _places(lines, old_lines)
    if len(places) > 1:
        return NotChanged(MORE_THAN_ONCE)
    if not places:
        return _not_found(lines, old)
    start = places[0]
    after = "\n".join([*lines[:start], *new_lines, *lines[start + len(old_lines) :]])
    if not after.strip():
        return NotChanged(NOTHING_LEFT)
    return NotChanged(SAME_ALREADY) if after == body else after


def _lines(text: str) -> list[str]:
    # A model often ends a line with a line break, or starts one with it.
    kept = text.strip("\n")
    return kept.split("\n") if kept.strip() else []


def _places(lines: Sequence[str], wanted: Sequence[str]) -> list[int]:
    seen, asked = [line.rstrip() for line in lines], [line.rstrip() for line in wanted]
    return [
        place
        for place in range(len(seen) - len(asked) + 1)
        if seen[place : place + len(asked)] == asked
    ]


def _not_found(lines: Sequence[str], old: str) -> NotChanged:
    holding = [line for line in lines if old.strip() in line]
    if len(holding) != 1:
        return NotChanged(NOT_FOUND)
    return NotChanged(PART_OF_A_LINE.format(line=holding[0]), quotes=True)
