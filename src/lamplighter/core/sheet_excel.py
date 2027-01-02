"""Makes the Excel file of a sheet: what it is called, what is in it, and its bytes."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date

from lamplighter.core.artifact_file_name import file_name
from lamplighter.core.artifact_tabs import held_as
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_book import sheet_book
from lamplighter.core.sheet_filter import showing
from lamplighter.core.sheet_values import TableValues, work_out
from lamplighter.ports import (
    ArtifactAt,
    BookTab,
    Failure,
    SheetCalculator,
    Workbook,
    WorkbookWriter,
    WorkedOut,
)

EXCEL_ENDING = ".xlsx"
EXCEL_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True, slots=True)
class ExcelFile:
    """The Excel file of a sheet, with every text and number it holds."""

    name: str
    data: bytes
    words: str


@dataclass(frozen=True, slots=True)
class ExcelMaker:
    """Works a sheet out, and writes it as an Excel file."""

    calculator: SheetCalculator
    writer: WorkbookWriter

    async def file_of(self, at: ArtifactAt, today: date) -> ExcelFile | Failure:
        """Make the file, one tab for each table."""
        tables = await self.worked_out(at, today)
        if isinstance(tables, Failure):
            return tables
        # The time of the sheet, and not of the call, so that the same sheet gives
        # the same bytes each time that day.
        made_at = at.head.changed_at
        seen = [
            (
                table,
                values,
                (await showing(self.calculator, table, values, today)).totals,
            )
            for table, values in tables
        ]
        book = sheet_book(at.head.title, at.look, seen, made_at, today)
        data = await self.writer.write(book)
        if isinstance(data, Failure):
            return data
        name = file_name(at.head.title, EXCEL_ENDING)
        return ExcelFile(name, data, words_in(book))

    async def worked_out(
        self, at: ArtifactAt, today: date
    ) -> list[tuple[SheetTable, TableValues]] | Failure:
        """Give each table with what its formulas come to."""
        found: list[tuple[SheetTable, TableValues]] = []
        for table in _tables(at):
            values = await work_out(self.calculator, table, today)
            if isinstance(values, Failure):
                return values
            found.append((table, values))
        return found


def _tables(at: ArtifactAt) -> Iterator[SheetTable]:
    """Give the tables of every tab. A table alone in its tab goes by the tab's name."""
    for name, sheet in held_as(at, "sheet"):
        tables = tables_of(sheet)
        if name and len(tables) == 1:
            tables = (replace(tables[0], name=name),)
        yield from tables


def words_in(book: Workbook) -> str:
    """Give all that a workbook says, one thing on each line.

    It is read from what is written and not from the sheet, so nothing that goes
    into the file is missed.
    """
    return "\n".join((book.title, *(text for tab in book.tabs for text in _in(tab))))


def _in(tab: BookTab) -> Iterator[str]:
    yield tab.name
    for column in tab.columns:
        yield from column.choices
    for kept in tab.filters:
        # A filter can name a value that no row has any more.
        yield from (_said(value) for value in kept.one_of or ())
    for row in tab.rows:
        for cell in row:
            if cell is None:
                continue
            yield _said(cell.value)
            if cell.formula is not None:
                yield cell.formula


def _said(value: WorkedOut) -> str:
    # A phone number may be kept as a number, which Python writes with `.0`.
    if isinstance(value, float):
        return f"{value:.15g}"
    return "" if value is None else str(value)
