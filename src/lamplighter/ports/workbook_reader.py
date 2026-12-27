"""The port for the workbook reader: the cells of an Excel file, as plain values."""

from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure

# The largest file taken, the same as for any other file.
MOST_WORKBOOK_BYTES = 50_000_000
# The most cells taken from one file, about 25,000 rows of 20 columns.
MOST_WORKBOOK_CELLS = 500_000

# What a workbook can hold that is no cell. Each is named when the file has it.
type NotCells = Literal["charts", "pictures", "macros", "pivot tables"]


@dataclass(frozen=True, slots=True)
class ReadCell:
    """One cell that holds something. Its row and column count from 1.

    `value` is what the cell shows: for a formula its last answer, or None when
    the file has none or it was an error. A day is a text, `2026-01-31`, with
    `is_day` set, and `2026-01-31 09:30` for one with a time. `format` is
    Excel's code for how a number is written, such as `0.00%`.
    """

    row: int
    column: int
    value: bool | int | float | str | None
    formula: str | None = None
    format: str = ""
    is_day: bool = False


@dataclass(frozen=True, slots=True)
class CellNote:
    """A note somebody put on a cell."""

    row: int
    column: int
    text: str


@dataclass(frozen=True, slots=True)
class NamedTable:
    """An area that Excel knows as a table, whose columns formulas can name.

    `columns` are the names from `first_column` on. The rows are those of the
    cells alone, with no header or total.
    """

    name: str
    first_row: int
    last_row: int
    first_column: int
    columns: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReadTab:
    """One tab of a workbook, with its cells row by row."""

    name: str
    cells: tuple[ReadCell, ...]
    notes: tuple[CellNote, ...] = ()
    tables: tuple[NamedTable, ...] = ()


@dataclass(frozen=True, slots=True)
class ReadWorkbook:
    """The tabs of a workbook in order, and what it holds that is no cell."""

    tabs: tuple[ReadTab, ...]
    not_cells: tuple[NotCells, ...] = ()


class WorkbookReader(Protocol):
    """Reads an Excel file from anywhere, without trusting anything in it.

    Callers can rely on this:

    - `read` gives every cell that holds something, or a Failure. It never
      leaves a cell out in silence. A formula comes as it was written, and is
      never worked out.
    - It runs no macro, opens no link and changes nothing. The same bytes give
      the same result each time, so a call may be made again after a kill.
    - No text holds a zero byte or half a character.
    - A Failure is `too_large` for more than 50,000,000 bytes or 500,000
      cells, `denied` for a file with a password, `invalid_input` for bytes
      that are no `.xlsx` or `.xlsm` file, a damaged one, or one that takes
      too long, and `unavailable` when the reader itself could not run. Only
      the last is worth trying again.
    - An expected failure is never raised, and a cancelled call leaves nothing
      running.
    """

    async def read(self, data: bytes) -> ReadWorkbook | Failure:
        """Give every cell of every tab."""
        ...
