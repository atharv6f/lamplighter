"""Says which rows of a sheet are marked with a color, and what that color is."""

from collections.abc import Mapping, Sequence

from lamplighter.core.sheet import NO_MARK, MarkColor, SheetTable
from lamplighter.ports import CellError, WorkedOut

# How each color looks at its fullest. A row gets little of it over the page.
_INKS: Mapping[MarkColor, tuple[int, int, int]] = {
    "yellow": (255, 212, 0),
    "orange": (255, 140, 0),
    "red": (255, 69, 58),
    "green": (48, 190, 90),
    "blue": (10, 132, 255),
}
# How much of the ink a row gets, in hundredths. The app's page has the same.
_SHARES: Mapping[MarkColor, int] = {
    "yellow": 40,
    "orange": 28,
    "red": 22,
    "green": 24,
    "blue": 20,
}


def row_colors(
    table: SheetTable, answers: Mapping[str, Sequence[WorkedOut]]
) -> tuple[MarkColor | None, ...]:
    """Give the one color each row shows, by what each mark's formula came to.

    A later mark lies over an earlier one, and a row's own over them all.
    """
    colors: list[MarkColor | None] = []
    for at, row in enumerate(table.rows):
        color = None if row.mark == NO_MARK else row.mark
        if row.mark is None:
            for mark in table.marks:
                if mark.part_id in answers and is_marked(answers[mark.part_id][at]):
                    color = mark.color
        colors.append(color)
    return tuple(colors)


def is_marked(answer: WorkedOut) -> bool:
    """Say whether a mark's formula came to yes. As in Excel, any number but 0 is."""
    if isinstance(answer, CellError | str):
        return False
    return bool(answer)


def color_on_white(color: MarkColor) -> str:
    """Give the color of a marked row on white paper, such as `#ffee99`."""
    share = _SHARES[color]
    mixed = [(255 * (100 - share) + ink * share + 50) // 100 for ink in _INKS[color]]
    return "#" + "".join(f"{each:02x}" for each in mixed)
