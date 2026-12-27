"""Writes an Excel file as text, for a model to read: each tab, row by row.

Each row has its number and each column its letters, so a formula or a note
can be told by the place Excel calls it by.
"""

import csv
import io
from collections.abc import Iterator, Mapping, Sequence

from lamplighter.core.cell_refs import column_letters
from lamplighter.ports import ReadCell, ReadTab, ReadWorkbook

# A column of a thousand formulas says little more than its first ones.
_MOST_FORMULAS = 200


def workbook_text(book: ReadWorkbook) -> str:
    """Give every tab with what its cells show, then its formulas and notes."""
    said = [_tab_text(tab) for tab in book.tabs]
    if book.not_cells:
        said.append(f"The file also holds {', '.join(book.not_cells)}, not shown here.")
    return "\n\n".join(said)


def _tab_text(tab: ReadTab) -> str:
    title = f"Tab {tab.name}"
    if not tab.cells:
        return f"{title}, empty"
    lines = [f"{title}:", _values(tab.cells), *_formulas(tab.cells)]
    if tab.notes:
        lines.append("Notes:")
        lines += [
            f"{column_letters(note.column)}{note.row}: {' '.join(note.text.split())}"
            for note in tab.notes
        ]
    return "\n".join(lines)


def _values(cells: Sequence[ReadCell]) -> str:
    """Give the cells as CSV, with the columns' letters over them."""
    columns = sorted({cell.column for cell in cells})
    rows: dict[int, dict[int, ReadCell]] = {}
    for cell in cells:
        rows.setdefault(cell.row, {})[cell.column] = cell
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row", *map(column_letters, columns)])
    for row, held in rows.items():
        writer.writerow([row, *_row(held, columns)])
    return out.getvalue().rstrip("\n")


def _row(held: Mapping[int, ReadCell], columns: Sequence[int]) -> Iterator[object]:
    for column in columns:
        cell = held.get(column)
        yield "" if cell is None or cell.value is None else cell.value


def _formulas(cells: Sequence[ReadCell]) -> Iterator[str]:
    held = [cell for cell in cells if cell.formula is not None]
    if held:
        yield "Formulas:"
    for cell in held[:_MOST_FORMULAS]:
        yield f"{column_letters(cell.column)}{cell.row}: {cell.formula}"
    if len(held) > _MOST_FORMULAS:
        yield f"and {len(held) - _MOST_FORMULAS} more"
