"""Makes the files of a sheet: Excel, with real formulas, and CSV."""

import io
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifact_files import Zipped, file_name
from lamplighter.core.sheet import SheetTable, read_sheet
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
        names = _names_apart([table.name for table, _ in tables])
        return Zipped(_zip_of(zip(names, files, strict=True)))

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


def _names_apart(titles: Sequence[str]) -> list[str]:
    """Give each table's file a name, with a number behind one that is used."""
    used: set[str] = set()
    names: list[str] = []
    for title in titles:
        name, count = file_name(title, ".csv"), 1
        # A Mac takes two names for one file when only their capitals differ.
        while name.casefold() in used:
            count += 1
            name = file_name(title, f" {count}.csv")
        used.add(name.casefold())
        names.append(name)
    return names


def _zip_of(files: Iterable[tuple[str, bytes]]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, data in files:
            # With no time of its own each has the same one, so a file that is
            # asked for in pieces has the same bytes each time.
            entry = zipfile.ZipInfo(name)
            packed.writestr(entry, data, zipfile.ZIP_DEFLATED)
    return out.getvalue()
