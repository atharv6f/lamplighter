"""Makes the files of a sheet: Excel, with real formulas, and CSV."""

import io
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.app.link.artifact_files import Zipped
from lamplighter.core.artifact_file_name import file_name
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
        names = _names_apart([table.name for table, _ in tables])
        return Zipped(_zip_of(zip(names, files, strict=True)))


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
