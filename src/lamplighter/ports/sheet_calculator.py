"""The port that works out the formulas of a sheet."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure

# The longest text a cell may hold, as in Excel.
MOST_CELL_CHARS = 32_767
# As many as Excel takes.
MOST_GRID_ROWS = 1_048_576
MOST_GRID_COLUMNS = 16_384


@dataclass(frozen=True, slots=True)
class Formula:
    """A formula in Excel's language, with cells by their place: `=B2*C2`."""

    text: str


@dataclass(frozen=True, slots=True)
class CellError:
    """What a cell shows when its formula has no answer, such as `#DIV/0!`."""

    code: str


type CellValue = None | bool | int | float | str
type WorkedOut = CellValue | CellError
# Rows of cells from A1 on. The rows need not be equally long.
type Grid = tuple[tuple[CellValue | Formula, ...], ...]


class SheetCalculator(Protocol):
    """Works out formulas as Excel does.

    Callers can rely on this:

    - `work_out` gives a grid of the same shape, with what each formula comes
      to in its place. Every other cell comes back as it was given. A text is
      never read as a formula, also one that starts with `=`.
    - A formula with no answer is a `CellError` in its own cell and in the
      cells that use it, never a Failure. One that needs its own answer is
      `#CIRC!`. An answer over 32,767 characters is `#VALUE!`.
    - A day is its number in Excel, where 1 January 2026 is 46023.
    - The same grid gives the same answers each time, as long as no formula
      asks for the time or for chance, so a call may be made again after a
      kill. It changes nothing.
    - A Failure is `too_large` for a grid that is larger than Excel's or takes
      too long, `invalid_input` for a formula that ends the calculator, and
      `unavailable` when it could not run. Only the last is worth trying again.
    - An expected failure is never raised, and a cancelled call leaves nothing
      running.
    """

    async def work_out(self, grid: Grid) -> tuple[tuple[WorkedOut, ...], ...] | Failure:
        """Give the grid with every formula worked out."""
        ...
