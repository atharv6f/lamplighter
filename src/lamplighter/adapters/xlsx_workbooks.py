"""Makes Excel files with XlsxWriter, which only ever writes them."""

# XlsxWriter comes without whole types.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false
# pyright: reportArgumentType=false

import asyncio
import io
import re
from collections.abc import Iterable, Iterator
from datetime import datetime

from xlsxwriter import Workbook as XlsxFile
from xlsxwriter.format import Format
from xlsxwriter.worksheet import Worksheet

from lamplighter.ports import (
    MOST_GRID_COLUMNS,
    MOST_GRID_ROWS,
    BookCell,
    BookFilter,
    BookStyle,
    BookTab,
    CellError,
    Failure,
    Workbook,
)

_LONGEST_TAB_NAME = 31
_NOT_IN_A_TAB_NAME = re.compile(r"[\[\]:*?/\\\x00-\x1f]")
# XML has no way to write these, and one of them makes Excel call the whole file
# damaged. XlsxWriter sees to a plain text, and not to a formula or its answer.
_NOT_IN_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
# Excel takes a list of choices only up to this many characters, commas
# included, and splits it at every comma. The list stands in quotes in a
# formula, so a quote in it would end it, and what follows would be run.
_LONGEST_CHOICES = 255
_SOURCE = "xlsx_workbooks"


class XlsxWorkbooks:
    """Makes each file in memory. Satisfies WorkbookWriter."""

    async def write(self, book: Workbook) -> bytes | Failure:
        """Make the file on a thread, since a long one takes seconds."""
        if any(map(_is_too_large, book.tabs)):
            return Failure(
                "too_large", "none", "This sheet is too large for Excel.", _SOURCE
            )
        return await asyncio.to_thread(_written, book)


def _is_too_large(tab: BookTab) -> bool:
    return len(tab.rows) > MOST_GRID_ROWS or len(tab.columns) > MOST_GRID_COLUMNS


def _written(book: Workbook) -> bytes:
    out = io.BytesIO()
    # The second writes a new function, such as XLOOKUP, under the longer
    # name that Excel keeps it by.
    file = XlsxFile(out, {"in_memory": True, "use_future_functions": True})
    made_at = datetime.fromisoformat(book.made_at).replace(tzinfo=None)
    file.set_properties({"title": book.title, "created": made_at})
    styles = _Styles(file)
    for name, tab in zip(_tab_names(book.tabs), book.tabs, strict=True):
        _write_tab(file.add_worksheet(name), tab, styles)
    file.close()
    return out.getvalue()


class _Styles:
    """The file's own copy of each style, made once."""

    def __init__(self, file: XlsxFile) -> None:
        self._file = file
        self._made: dict[BookStyle, Format] = {}

    def of(self, style: BookStyle) -> Format:
        if style not in self._made:
            self._made[style] = self._file.add_format(_as_xlsx(style))
        return self._made[style]


def _as_xlsx(style: BookStyle) -> dict[str, object]:
    look: dict[str, object] = {
        "font_name": style.font,
        "font_size": style.size,
        "font_color": style.color,
        "num_format": style.number,
        "bold": style.bold,
        "align": "right" if style.right else "left",
        "valign": "vcenter",
    }
    if style.line_below is not None:
        look |= {"bottom": 1, "bottom_color": style.line_below}
    if style.fill is not None:
        look |= {"bg_color": style.fill}
    return look


def _write_tab(sheet: Worksheet, tab: BookTab, styles: _Styles) -> None:
    sheet.hide_gridlines(2)
    for place, column in enumerate(tab.columns):
        sheet.set_column(place, place, column.width)
    for row, cells in enumerate(tab.rows):
        for column, cell in enumerate(cells):
            if cell is not None:
                _write_cell(sheet, row, column, cell, styles.of(cell.style))
    sheet.freeze_panes(tab.header + 1, 0)
    if not tab.listed or not tab.columns:
        return
    first, last = tab.header + 1, tab.header + tab.listed
    sheet.autofilter(tab.header, 0, last, len(tab.columns) - 1)
    for kept in tab.filters:
        _write_filter(sheet, kept)
    for row in tab.hidden:
        # Excel hides rows by a filter only when it is pressed, not on opening.
        sheet.set_row(row, None, None, {"hidden": True})
    for place, column in enumerate(tab.columns):
        if _can_offer(column.choices):
            rule = {"validate": "list", "source": list(map(_plain, column.choices))}
            # Another answer is allowed: a list in the file is a help, not a rule.
            rule |= {"show_error": False}
            sheet.data_validation(first, place, last, place, rule)


def _write_filter(sheet: Worksheet, kept: BookFilter) -> None:
    if kept.one_of is not None:
        words = [
            "Blanks"
            if value in (None, "")
            else str(value).upper()
            if isinstance(value, bool)
            else _plain(value)
            for value in kept.one_of
        ]
        sheet.filter_column_list(kept.column, words)
        return
    ends = [
        f"x {sign} {end:.15g}"
        for sign, end in ((">=", kept.low), ("<=", kept.high))
        if end is not None
    ]
    if ends:
        sheet.filter_column(kept.column, " and ".join(ends))


def _can_offer(choices: tuple[str, ...]) -> bool:
    if not choices or any(sign in choice for choice in choices for sign in ',"'):
        return False
    return len(",".join(choices)) <= _LONGEST_CHOICES


def _write_cell(
    sheet: Worksheet, row: int, column: int, cell: BookCell, look: Format
) -> None:
    shown = cell.value.code if isinstance(cell.value, CellError) else cell.value
    if cell.formula is not None:
        answer = _plain(shown) if isinstance(shown, str) else shown
        # An answer has to be written also when it is nothing.
        answer = "" if answer is None else answer
        sheet.write_formula(row, column, _plain(cell.formula), look, answer)
        return
    match shown:
        case None:
            sheet.write_blank(row, column, None, look)
        case bool():
            sheet.write_boolean(row, column, shown, look)
        case int() | float():
            sheet.write_number(row, column, shown, look)
        case str():
            sheet.write_string(row, column, shown, look)


def _plain(text: str) -> str:
    return _NOT_IN_XML.sub("", text)


def _tab_names(tabs: Iterable[BookTab]) -> Iterator[str]:
    """Give each tab a name Excel takes, with a number behind one that is used."""
    used: set[str] = set()
    for tab in tabs:
        # Excel takes no quote at either end.
        plain = _NOT_IN_A_TAB_NAME.sub(" ", tab.name).strip().strip("'").strip()
        name = plain[:_LONGEST_TAB_NAME].rstrip(" '") or "Sheet"
        count = 1
        # Excel keeps "History" for itself.
        while name.casefold() in used or name.casefold() == "history":
            count += 1
            behind = f" {count}"
            name = (plain or "Sheet")[: _LONGEST_TAB_NAME - len(behind)] + behind
        used.add(name.casefold())
        yield name
