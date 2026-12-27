"""Real Excel files for tests, all made up. openpyxl saves no answers of formulas."""

import io
import zipfile
from collections.abc import Sequence

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.worksheet.worksheet import Worksheet

type Rows = Sequence[Sequence[object]]


def saved(book: Workbook) -> bytes:
    """Give the bytes of a workbook."""
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def tab(book: Workbook, name: str, rows: Rows) -> Worksheet:
    """Add a tab with these rows."""
    sheet = book.create_sheet(name)
    for row in rows:
        sheet.append(row)
    return sheet


def workbook(**tabs: Rows) -> bytes:
    """Give the bytes of a workbook with these tabs."""
    book = Workbook()
    for sheet in book.worksheets:
        book.remove(sheet)
    for name, rows in tabs.items():
        tab(book, name, rows)
    return saved(book)


def flat_costs() -> bytes:
    """Give a workbook as somebody makes one: a title, a rate, a table, a total."""
    book = Workbook()
    for sheet in book.worksheets:
        book.remove(sheet)
    costs = tab(
        book,
        "Costs",
        (
            ("Flat costs for a year",),
            ("Tax rate", 0.2),
            (),
            ("Cost", "Each time", "Times", "First year", "Share"),
            ("Rent", 2440, 12, "=B5*C5", "=D5/D$8"),
            ("Internet", 60, 12, "=B6*C6", "=D6/D$8"),
            ("Movers", 780, 1, "=B7*C7", "=D7/D$8"),
            ("Total", None, None, "=SUM(D5:D7)"),
            ("Tax", None, None, "=D8*$B$2"),
        ),
    )
    costs["B2"].number_format = "0%"
    for row in range(5, 8):
        costs.cell(row, 2).number_format = '"$"#,##0.00'
    costs["B5"].comment = Comment("Goes up in May", "Sam")
    return saved(book)


def with_part(data: bytes, name: str, part: bytes) -> bytes:
    """Give an Excel file with one more part in it, or another in its place."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for each in old.namelist():
            if each != name:
                new.writestr(each, old.read(each))
        new.writestr(name, part, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def part_of(data: bytes, name: str) -> str:
    """Give one part of an Excel file as text."""
    with zipfile.ZipFile(io.BytesIO(data)) as parts:
        return parts.read(name).decode()
