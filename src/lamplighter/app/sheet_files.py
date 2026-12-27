"""Makes the files of a sheet: Excel, with real formulas, and CSV."""

from dataclasses import dataclass
from datetime import date

from lamplighter.core.sheet import SheetTable, read_sheet
from lamplighter.core.sheet_book import sheet_book, tables_csv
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

    async def csv(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the CSV file."""
        tables = await self._worked_out(at, today)
        return tables if isinstance(tables, Failure) else tables_csv(tables)

    async def _worked_out(
        self, at: ArtifactAt, today: date
    ) -> list[tuple[SheetTable, TableValues]] | Failure:
        found: list[tuple[SheetTable, TableValues]] = []
        for table in read_sheet(at.parts):
            values = await work_out(self.calculator, table, today)
            if isinstance(values, Failure):
                return values
            found.append((table, values))
        return found
