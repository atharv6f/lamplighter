"""How a model is shown an Excel file."""

from lamplighter.core.workbook_text import workbook_text
from lamplighter.ports import CellNote, ReadCell, ReadTab, ReadWorkbook


def test_each_tab_has_its_rows_formulas_and_notes_by_place() -> None:
    cells = (
        ReadCell(1, 1, "Tea, green"),
        ReadCell(1, 28, "Cups"),
        ReadCell(3, 28, 6, "=2*3"),
    )
    book = ReadWorkbook(
        (ReadTab("Teas", cells, (CellNote(3, 28, "Ask\nSam"),)), ReadTab("More", ())),
        ("charts",),
    )
    assert workbook_text(book) == (
        'Tab Teas:\nrow,A,AB\n1,"Tea, green",Cups\n3,,6\n'
        "Formulas:\nAB3: =2*3\nNotes:\nAB3: Ask Sam\n\n"
        "Tab More, empty\n\n"
        "The file also holds charts, not shown here."
    )


def test_only_the_first_of_many_formulas_are_shown() -> None:
    cells = tuple(ReadCell(row, 1, row, f"={row}") for row in range(1, 203))
    text = workbook_text(ReadWorkbook((ReadTab("Teas", cells),)))
    assert "A200: =200\nand 2 more" in text and "A201: =201" not in text
