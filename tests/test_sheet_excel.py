"""The words of an Excel file, which are held against what may leave an account."""

from lamplighter.core.sheet_excel import words_in
from lamplighter.ports import (
    BookCell,
    BookColumn,
    BookFilter,
    BookStyle,
    BookTab,
    Workbook,
)

PLAIN = BookStyle("Calibri", 11, "#000000")


def test_every_word_and_number_of_the_file_is_told() -> None:
    column = BookColumn(120, choices=("Paid", "Owed"))
    row = (
        BookCell("Who to call", PLAIN),
        # A phone number with nothing around it reads as an amount.
        BookCell(4155550132.0, PLAIN),
        None,
        BookCell(None, PLAIN),
        BookCell(68.5, PLAIN, formula="=SUM(B2:B3)"),
    )
    kept = BookFilter(0, one_of=("Gone to Alma", None))
    tab = BookTab("Receipts", (column,), (row,), 0, 1, filters=(kept,))
    book = Workbook("January", (tab,), "")
    assert words_in(book).split("\n") == [
        "January",
        "Receipts",
        "Paid",
        "Owed",
        "Gone to Alma",
        "",
        "Who to call",
        "4155550132",
        "",
        "68.5",
        "=SUM(B2:B3)",
    ]
