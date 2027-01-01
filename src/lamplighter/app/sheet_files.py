"""Makes the files of a sheet: Excel, with real formulas, and CSV."""

from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifact_files import Zipped
from lamplighter.app.zipped_files import zipped
from lamplighter.core.sheet_book import table_csv
from lamplighter.core.sheet_excel import ExcelMaker
from lamplighter.ports import ArtifactAt, Failure


@dataclass(frozen=True)
class SheetFiles:
    """Makes both files of a sheet, with what each formula comes to in them."""

    maker: ExcelMaker

    async def excel(self, at: ArtifactAt, today: date) -> bytes | Failure:
        """Make the Excel file, one tab for each table."""
        made = await self.maker.file_of(at, today)
        return made if isinstance(made, Failure) else made.data

    async def csv(self, at: ArtifactAt, today: date) -> bytes | Zipped | Failure:
        """Make the CSV file, or one for each table when there are more.

        CSV holds one table. A program that opens it takes the first line for
        the columns' names.
        """
        tables = await self.maker.worked_out(at, today)
        if isinstance(tables, Failure):
            return tables
        files = [table_csv(table, values) for table, values in tables]
        if len(files) == 1:
            return files[0]
        return zipped([table.name for table, _ in tables], files, ".csv")
