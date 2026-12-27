"""The program that opens an Excel file from outside, and gives its cells.

It is run by its path, never imported by the harness, so a file made to break
the reader, or to fill the memory, breaks this short-lived program and not the
service. The file comes on standard input. The output is JSON: the tabs with
their cells, or the `problem` that means there is nothing. It imports nothing
of the harness, to start quickly.
"""

# openpyxl comes without whole types.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportUnknownVariableType=false, reportMissingTypeStubs=false
# pyright: reportMissingModuleSource=false

import io
import json
import signal
import sys
import warnings
import zipfile
from datetime import date, datetime, time, timedelta
from typing import Any, NoReturn

from openpyxl import load_workbook
from openpyxl.reader import excel
from openpyxl.utils import range_boundaries
from openpyxl.workbook.workbook import Workbook
from openpyxl.worksheet._reader import WorksheetReader

# How a file starts that is no zip: an old `.xls`, or a new one with a password.
_OLD_OR_LOCKED = b"\xd0\xcf\x11\xe0"
# In such a file the name of the part that holds the locked workbook.
_LOCKED = "EncryptedPackage".encode("utf-16-le")
_NOT_CELLS = (
    ("charts", "xl/charts/"),
    ("pictures", "xl/media/"),
    ("macros", "xl/vbaProject.bin"),
    ("pivot tables", "xl/pivotTables/"),
)


def refuse(problem: str) -> NoReturn:
    """Say why there is nothing, and end."""
    print(json.dumps({"problem": problem}))
    sys.exit()


def names_in(data: bytes, most_unpacked: int) -> list[str]:
    """Give the names of the file's parts, once it may be opened at its size."""
    if data.startswith(_OLD_OR_LOCKED):
        refuse("locked" if _LOCKED in data else "old")
    try:
        parts = zipfile.ZipFile(io.BytesIO(data))
        names = parts.namelist()
        # Python's own reader stops at the size a part says it has, so a part
        # that lies about it is cut there and doesn't fill the memory.
        if sum(part.file_size for part in parts.infolist()) > most_unpacked:
            refuse("too_many_cells")
    except zipfile.BadZipFile:
        refuse("damaged")
    if "xl/workbook.xml" not in names:
        refuse("no_workbook")
    return names


def only_cells() -> None:
    """Make openpyxl leave out all but the cells: charts, pictures, joined cells.

    It would open each picture with an image library, and would make a cell
    for every place of a joined area, which can be the whole tab.
    """

    def no_drawings(*_: object) -> tuple[list[object], list[object]]:
        return [], []

    def not_joined(_: object) -> None:
        return None

    # Neither is a name openpyxl offers, so its types don't know them.
    files: Any = excel
    sheets: Any = WorksheetReader
    files.find_images = no_drawings
    sheets.bind_merged_cells = not_joined


def plain(value: Any) -> tuple[Any, bool]:
    """Give what a cell shows as JSON can hold it, and whether it is a day."""
    match value:
        case datetime():
            if value.time() == time():
                return value.date().isoformat(), True
            return value.isoformat(" ", "minutes"), True
        case date():
            return value.isoformat(), True
        case time() | timedelta():
            return str(value), False
        case str():
            return cleaned(value), False
        case _:
            return value, False


def cleaned(text: str) -> str:
    """Give the text with nothing in it that no log can hold."""
    return text.replace("\0", "").encode(errors="replace").decode()


def formula_in(value: Any, kind: str) -> str | None:
    """Give the formula a cell holds, or None for a cell with a plain value.

    One that fills many cells at once is an object, with its text in it or, for
    a table of what-ifs, with none.
    """
    if kind != "f":
        return None
    text = value if isinstance(value, str) else getattr(value, "text", None)
    return cleaned(text or "=TABLE()")


def held_by(tab: Any) -> list[Any]:
    """Give the cells there are, row by row.

    openpyxl's own ways go through every place up to the last cell, and make a
    cell for each. One cell far away is then a program that never ends.
    """
    return [cell for _, cell in sorted(tab._cells.items(), key=lambda held: held[0])]


def cells_of(formulas: Any, answers: Any) -> list[list[Any]]:
    """Give each cell of a tab that holds something, row by row."""
    told: list[list[Any]] = []
    for cell in held_by(formulas):
        if cell.value is None:
            continue
        answer = answers.cell(cell.row, cell.column)
        value, is_day = plain(None if answer.data_type == "e" else answer.value)
        formula = formula_in(cell.value, cell.data_type)
        told.append([cell.row, cell.column, value, formula, cell.number_format, is_day])
    return told


def notes_of(tab: Any) -> list[list[Any]]:
    """Give the notes on a tab's cells."""
    return [
        [cell.row, cell.column, cleaned(cell.comment.text)]
        for cell in held_by(tab)
        if cell.comment is not None and cell.comment.text.strip()
    ]


def tables_of(tab: Any) -> list[dict[str, Any]]:
    """Give the areas of a tab that Excel knows as tables."""
    told: list[dict[str, Any]] = []
    for table in tab.tables.values():
        area: Any = range_boundaries(table.ref)
        left, top, _, bottom = area
        first = top + (table.headerRowCount or 0)
        last = bottom - (table.totalsRowCount or 0)
        names = [cleaned(str(column.name)) for column in table.tableColumns]
        told.append(
            {
                "name": cleaned(table.name),
                "first_row": first,
                "last_row": last,
                "first_column": left,
                "columns": names,
            }
        )
    return told


def main() -> None:
    """Read the file, and write its cells."""
    seconds, most_cells, most_unpacked = map(int, sys.argv[1:])
    # The system ends the program then, whatever the reader is doing.
    signal.alarm(seconds)
    # What it can't keep when it saves a file again. Nothing is saved here.
    warnings.simplefilter("ignore")
    only_cells()
    data = sys.stdin.buffer.read()
    names = names_in(data, most_unpacked)
    tabs: list[dict[str, Any]] = []
    try:
        formulas: Workbook = load_workbook(io.BytesIO(data), keep_links=False)
        answers: Workbook = load_workbook(
            io.BytesIO(data), keep_links=False, data_only=True
        )
        for tab in formulas.worksheets:
            tabs.append(
                {
                    "name": cleaned(tab.title),
                    "cells": cells_of(tab, answers[tab.title]),
                    "notes": notes_of(tab),
                    "tables": tables_of(tab),
                }
            )
    # Whatever a damaged file makes the reader raise, it can't be read.
    except Exception:
        refuse("damaged")
    if sum(len(tab["cells"]) for tab in tabs) > most_cells:
        refuse("too_many_cells")
    not_cells = [
        what
        for what, start in _NOT_CELLS
        if any(name.startswith(start) for name in names)
    ]
    json.dump({"tabs": tabs, "not_cells": not_cells}, sys.stdout)


if __name__ == "__main__":
    main()
