"""The cells of a crash table: each point a write reaches, with its call's class.

Both crash tables, on the chat path and on the service, kill at the writes
of each calm run, and split their cells into parts the same way.
"""

from collections.abc import Sequence

import pytest

from lamplighter.ports import ActionClass
from tests.crash_points import PATH_POINTS
from tests.faults.hook import Passed

type Cell = tuple[str, ActionClass | None]

SIDES = ("before", "after")


def cells_of(passed: Sequence[Passed], action_class: ActionClass) -> list[list[Cell]]:
    """Give the cells each write reaches.

    A point from the reply that names the call to the result that answers
    it is on the call's path, and its cell carries the class. Any
    other point is a cell of its own, with no class.
    """
    found: list[list[Cell]] = []
    on_path = answered = False
    for write in passed:
        # A scenario's first reply names its one call, and its later
        # replies name none.
        if "log.append:model_response" in write.points and not answered:
            on_path = True
        found.append(
            [
                (point, action_class if on_path and point in PATH_POINTS else None)
                for point in write.points
            ]
        )
        if "log.append:tool_result" in write.points:
            on_path, answered = False, True
    return found


def in_order(cells: set[Cell]) -> list[Cell]:
    """Give the cells in one fixed order, so each has its place in the table."""
    return sorted(cells, key=lambda cell: (cell[0], cell[1] or ""))


def in_part(part: str, cell: Cell, table: Sequence[Cell]) -> bool:
    """Say whether the cell is in the part `i/n` of the table, by its place in it."""
    place, _, count = part.partition("/")
    if not 0 <= int(place) < int(count):
        raise pytest.UsageError(f"--part {part} names no part: i must be 0 to n - 1")
    return table.index(cell) % int(count) == int(place)
