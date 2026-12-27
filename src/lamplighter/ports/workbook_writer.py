"""The port that makes an Excel file."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.sheet_calculator import WorkedOut


@dataclass(frozen=True, slots=True)
class BookStyle:
    """How a cell looks. `number` is Excel's own number format, such as `0.00`.

    Colors are `#` and six hex digits. `size` is in points.
    """

    font: str
    size: int
    color: str
    number: str = "General"
    bold: bool = False
    right: bool = False
    line_below: str | None = None
    fill: str | None = None


@dataclass(frozen=True, slots=True)
class BookCell:
    """One cell: what it shows, and the formula that gave it, `=B2*C2`, if any."""

    value: WorkedOut
    style: BookStyle
    formula: str | None = None


@dataclass(frozen=True, slots=True)
class BookColumn:
    """A column's width in characters, and the choices its cells offer, if any."""

    width: int
    choices: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BookTab:
    """One tab of the file. `rows` are its cells from A1 on, None for an empty one.

    `header` is the place of the row that names the columns, from 0, and the
    `listed` rows after it are the ones a filter and the choices are for.
    """

    name: str
    columns: tuple[BookColumn, ...]
    rows: tuple[tuple[BookCell | None, ...], ...]
    header: int
    listed: int


@dataclass(frozen=True, slots=True)
class Workbook:
    """An Excel file to make. `made_at` is a time as `Clock` writes it."""

    title: str
    tabs: tuple[BookTab, ...]
    made_at: str


class WorkbookWriter(Protocol):
    """Makes an Excel file.

    Callers can rely on this:

    - The file holds each formula with the value given for it, so a program
      that works nothing out, such as the Mac's preview, shows the right one.
    - A text stays a text: it is never made a formula or a link.
    - A tab's name is made to fit Excel's rules, and no two are the same.
    - The same workbook gives the same bytes. Nothing is written to the disk.
    - A Failure is `too_large` for more than Excel can hold. An expected
      failure is never raised.
    """

    async def write(self, book: Workbook) -> bytes | Failure:
        """Give the bytes of the `.xlsx` file."""
        ...
