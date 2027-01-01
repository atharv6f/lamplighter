"""Makes the files of a sheet: Excel, with real formulas, and CSV."""

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date

from lamplighter.app.link.artifact_files import Zipped
from lamplighter.app.zipped_files import zipped
from lamplighter.core.artifact_tabs import held_as
from lamplighter.core.sheet import SheetTable
from lamplighter.core.sheet_beside import tables_of
from lamplighter.core.sheet_book import sheet_book, table_csv
from lamplighter.core.sheet_values import TableValues, work_out
from lamplighter.ports import ArtifactAt, Failure, SheetCalculator, WorkbookWriter


@dataclass(frozen=True)
class SheetFiles:
    """Makes both files of a sheet, with what each formula comes to in them."""

    calculator: SheetCalculator
    writer: WorkbookWriter

    async def excel(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the Excel file, one tab for each table."""
        tables = await self._worked_out(at, today)
        if isinstance(tables, Failure):
            return tables
        # The time of the artifact, and not of the call, so that a file asked
        # for in pieces has the same bytes each time.
        made_at = at.head.changed_at
        return await self.writer.write(
            sheet_book(at.head.title, at.look, tables, made_at, today)
        )

    async def csv(self, at: ArtifactAt, today: date) -> bytes | Zipped | Failure:
        """Make the CSV file, or one for each table when there are more.

        CSV holds one table. A program that opens it takes the first line for
        the columns' names.
        """
        tables = await self._worked_out(at, today)
        if isinstance(tables, Failure):
            return tables
        files = [table_csv(table, values) for table, values in tables]
        if len(files) == 1:
            return files[0]
        return zipped([table.name for table, _ in tables], files, ".csv")

    async def _worked_out(
        self, at: ArtifactAt, today: date
    ) -> list[tuple[SheetTable, TableValues]] | Failure:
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
