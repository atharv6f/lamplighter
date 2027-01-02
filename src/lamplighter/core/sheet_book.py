"""Lays a sheet out as an Excel file, and writes a table as CSV.

The file looks as the sheet does in the app: the name, the numbers, then the
table with its totals. Its formulas are real, and each has its value beside it.
Every row is in it, in the order you see them, with your filters on. A total
under a filtered table counts the rows that show, and follows the filter in Excel.
A marked row has its color as it was when the file was made: whoever gets the
file tomorrow still sees which rows were new today.
"""

import csv
import io
from collections.abc import Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import date
from typing import TypeGuard

from lamplighter.core.excel_tab_names import excel_tab_names
from lamplighter.core.sheet import (
    AMOUNTS,
    CellForm,
    MarkColor,
    SheetColumn,
    SheetFilter,
    SheetNumber,
    SheetTable,
    day_number,
)
from lamplighter.core.sheet_filter import (
    ends_of,
    rows_in_order,
    rows_showing,
)
from lamplighter.core.sheet_formula import (
    BadFormula,
    Call,
    Named,
    Node,
    calls_in,
    columns_in,
    read_saved_formula,
    written,
)
from lamplighter.core.sheet_functions import OF_WHAT_SHOWS
from lamplighter.core.sheet_marks import color_on_white, row_colors
from lamplighter.core.sheet_shown import has_other_years, number_format, shown
from lamplighter.core.sheet_values import (
    GONE,
    Places,
    TableValues,
    places_of,
    row_cells,
)
from lamplighter.ports import (
    BookCell,
    BookColumn,
    BookFilter,
    BookStyle,
    BookTab,
    CellError,
    Formula,
    Look,
    Workbook,
    WorkedOut,
)

_LINE = "#e6e2db"
_NARROWEST = 10
_WIDEST = 48
# Room for the arrow of the filter beside a column's name.
_ARROW = 4
# The first rows are enough to choose a width by.
_ROWS_LOOKED_AT = 200
_IN_NUMBERS = frozenset("0123456789 .,()-/")

type _Line = tuple[BookCell | None, ...]


def sheet_book(
    title: str,
    look: Look,
    tables: Sequence[tuple[SheetTable, TableValues, Mapping[str, WorkedOut]]],
    made_at: str,
    today: date,
) -> Workbook:
    """Lay out the whole sheet, one tab for each table.

    With each table and its values come its totals of the rows that show, which
    are empty when no row is hidden.
    """
    names = excel_tab_names(table.name for table, _, _ in tables)
    layouts = [
        _TabLayout(*_as_ordered(table, values), seen, look, today, name)
        for name, (table, values, seen) in zip(names, tables, strict=True)
    ]
    # A formula reaches a column of another tab by that tab's name.
    whole = {
        part_id: place for each in layouts for part_id, place in each.seen_from_others()
    }
    return Workbook(title, tuple(each.tab(whole) for each in layouts), made_at)


def _as_ordered(
    table: SheetTable, values: TableValues
) -> tuple[SheetTable, TableValues]:
    """Put the rows in the order of the table's sort, as Excel itself would."""
    places = rows_in_order(table, values)
    marks = {
        part_id: tuple(answers[at] for at in places)
        for part_id, answers in values.marks.items()
    }
    rows = tuple(values.rows[at] for at in places)
    return (
        replace(table, rows=tuple(table.rows[at] for at in places)),
        replace(values, rows=rows, marks=marks),
    )


@dataclass(frozen=True)
class _TabLayout:
    """Lays out one table: its name, its line, its numbers, its rows, its totals.

    `name` is the tab's, and `seen` are the totals of the rows that show.
    """

    table: SheetTable
    values: TableValues
    seen: Mapping[str, WorkedOut]
    look: Look
    today: date
    name: str
    beside: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def this_year(self) -> int:
        """The year whose days are written without it."""
        return self.today.year

    def seen_from_others(self) -> Iterator[tuple[str, str]]:
        """Give each column with its place as a formula of another tab names it."""
        quoted = self.name.replace("'", "''")
        for part_id, place in self._places().wholes().items():
            yield part_id, f"'{quoted}'!{place}"

    def tab(self, whole: Mapping[str, str]) -> BookTab:
        """Give the whole tab. `whole` has the places of all columns of the file."""
        return replace(self, beside=whole)._tab()

    def _tab(self) -> BookTab:
        header = self._header()
        names = tuple(
            BookCell(column.name, self._style(column.form, color=self.look.quiet))
            for column in self.table.columns
        )
        lines = (*self._top(), names, *self._rows(), *self._totals())
        listed = len(self.table.rows)
        shown = rows_showing(self.table, self.values, self.today)
        hidden = frozenset(header + 1 + at for at in {*range(listed)} - {*shown})
        filters = tuple(map(self._filter, self.table.filters))
        return BookTab(
            self.name, self._columns(), lines, header, listed, filters, hidden
        )

    def _filter(self, kept: SheetFilter) -> BookFilter:
        ids = [column.part_id for column in self.table.columns]
        at = ids.index(kept.column)
        if kept.one_of is None:
            low, high = ends_of(kept, self.today)
            return BookFilter(at, None, _number_of(low), _number_of(high))
        if self.table.columns[at].form.type != "tick":
            return BookFilter(at, kept.one_of)
        ticks: dict[str, tuple[bool | None, ...]] = {
            "yes": (True,),
            "no": (False, None),
        }
        said = (ticks.get(words.casefold(), ()) for words in kept.one_of)
        return BookFilter(at, tuple(tick for each in said for tick in each))

    def _header(self) -> int:
        """Say how many lines stand above the columns' names."""
        numbers = 3 if self.table.numbers else 0
        return 1 + bool(self.table.note) + len(self.table.marks) + 1 + numbers

    def _places(self) -> Places:
        # The rows start under the columns' names, and Excel counts from 1.
        first = self._header() + 2
        places = places_of(self.table.columns, len(self.table.rows), first)
        return replace(places, beside=self.beside)

    def _top(self) -> Iterator[_Line]:
        yield (BookCell(self.table.name, self._heading()),)
        if self.table.note:
            yield (BookCell(self.table.note, self._plain(self.look.quiet)),)
        for mark in self.table.marks:
            # What each color means, for whoever gets the file.
            style = _filled(self._plain(self.look.text), mark.color)
            yield (BookCell(mark.name, style),)
        yield ()
        if self.table.numbers:
            quiet = self._plain(self.look.quiet)
            yield tuple(BookCell(each.name, quiet) for each in self.table.numbers)
            yield tuple(self._number(each) for each in self.table.numbers)
            yield ()

    def _number(self, number: SheetNumber) -> BookCell:
        style = self._heading(number_format(number.form, sign=True, with_year=True))
        value = self.values.numbers[number.part_id]
        return _cell(value, number.form, style, self._alone(number.formula))

    def _rows(self) -> Iterator[_Line]:
        styles = [
            self._style(column.form, number_format(column.form, False, with_year))
            for column, with_year in zip(
                self.table.columns, self._with_year(), strict=True
            )
        ]
        above = self._places().first - 1
        cells = row_cells(self.table, lambda tree, row: self._text(tree, row + above))
        colors = row_colors(self.table, self.values.marks)
        elsewhere = self._not_in_file()
        for given, answers, color in zip(cells, self.values.rows, colors, strict=True):
            yield tuple(
                _cell(
                    answer,
                    column.form,
                    _filled(style, color),
                    cell.text
                    if isinstance(cell, Formula) and column.part_id not in elsewhere
                    else None,
                )
                for column, style, cell, answer in zip(
                    self.table.columns, styles, given, answers, strict=True
                )
            )

    def _not_in_file(self) -> frozenset[str]:
        """Give the columns whose formula uses a table that isn't in this file."""
        trees = {
            column.part_id: read_saved_formula(column.formula, in_row=True)
            for column in self.table.columns
            if column.formula is not None
        }
        return frozenset(
            part_id
            for part_id, tree in trees.items()
            if not isinstance(tree, BadFormula) and not self._is_in_file(tree)
        )

    def _is_in_file(self, tree: Node) -> bool:
        """Say whether all tables a formula uses are in the file, when only a tab is."""
        out = self.table.ids_beside().values() - self.beside.keys()
        return not any(named.column in out for named in columns_in(tree))

    def _totals(self) -> Iterator[_Line]:
        if not self.values.totals:
            return
        yield tuple(
            None if column.total is None else self._total(column, column.total)
            for column in self.table.columns
        )

    def _total(self, column: SheetColumn, formula: str) -> BookCell:
        number = number_format(column.form, sign=True, with_year=True)
        style = replace(self._style(column.form, number), bold=True)
        value = self.values.totals[column.part_id]
        tree = read_saved_formula(formula, in_row=False)
        if self.table.filters and _counts_what_shows(tree, self.table):
            value = self.seen.get(column.part_id, value)
            return _cell(value, column.form, style, f"={self._of_what_shows(tree)}")
        return _cell(value, column.form, style, self._alone(formula))

    def _of_what_shows(self, tree: Node) -> str:
        """Write a total so that Excel leaves out the rows that a filter hides."""
        places = self._places()

        def of(named: Named) -> str:
            return places.of(named, None)

        def call(node: Call) -> str | None:
            number = OF_WHAT_SHOWS.get(node.name)
            if number is None or not isinstance(node.inputs[0], Named):
                return None
            return f"SUBTOTAL({number},{of(node.inputs[0])})"

        return written(tree, of, call)

    def _alone(self, saved: str) -> str | None:
        """Write a formula that belongs to no row, with places.

        None when it uses a table that isn't in the file: its value stands alone.
        """
        tree = read_saved_formula(saved, in_row=False)
        if isinstance(tree, BadFormula):
            return f"={GONE.code}"
        return f"={self._text(tree, None)}" if self._is_in_file(tree) else None

    def _text(self, tree: Node, row: int | None) -> str:
        places = self._places()
        return written(tree, lambda named: places.of(named, row))

    def _with_year(self) -> tuple[bool, ...]:
        """Say for each column whether its days need their year."""
        return tuple(
            column.form.type == "date"
            and has_other_years((row[at] for row in self.values.rows), self.this_year)
            for at, column in enumerate(self.table.columns)
        )

    def _columns(self) -> tuple[BookColumn, ...]:
        return tuple(
            BookColumn(self._width(at, column), column.form.choices)
            for at, column in enumerate(self.table.columns)
        )

    def _width(self, at: int, column: SheetColumn) -> int:
        looked_at = self.values.rows[:_ROWS_LOOKED_AT]
        longest = max(
            (len(shown(row[at], column.form, self.this_year)) for row in looked_at),
            default=0,
        )
        wanted = max(len(column.name) + _ARROW, longest + 2, _NARROWEST)
        return min(wanted, _WIDEST)

    def _plain(self, color: str) -> BookStyle:
        return BookStyle(self.look.text_font, self.look.text_size, color)

    def _heading(self, number: str = "General") -> BookStyle:
        look = self.look
        return BookStyle(look.heading_font, look.heading_size, look.text, number)

    def _style(
        self, form: CellForm, number: str = "General", color: str | None = None
    ) -> BookStyle:
        plain = self._plain(color or self.look.text)
        right = form.type in AMOUNTS
        return replace(plain, number=number, right=right, line_below=_LINE)


def _counts_what_shows(tree: Node | BadFormula, table: SheetTable) -> TypeGuard[Node]:
    """Say whether Excel can work a total out from the rows that show alone.

    It has that for a sum and a few more, each of one column. A total that needs
    another function, or another table, stays one of all rows.
    """
    if isinstance(tree, BadFormula):
        return False
    able = [
        call
        for call in calls_in(tree)
        if call.name in OF_WHAT_SHOWS and len(call.inputs) == 1
    ]
    named = [each.column for each in columns_in(tree)]
    own = {column.part_id for column in table.columns}
    return len(able) == len(named) > 0 and own.issuperset(named)


def _number_of(end: float | str | None) -> float | None:
    return float(day_number(end)) if isinstance(end, str) else end


def _filled(style: BookStyle, color: MarkColor | None) -> BookStyle:
    return style if color is None else replace(style, fill=color_on_white(color))


def _cell(
    value: WorkedOut, form: CellForm, style: BookStyle, formula: str | None
) -> BookCell:
    """Give a cell of the file, with a day as the number Excel has for it."""
    if form.type == "date" and isinstance(value, str):
        # A date column can hold a text that is no day. It stays one.
        with suppress(ValueError):
            value = day_number(value)
    return BookCell(value, style, formula)


def table_csv(table: SheetTable, values: TableValues) -> bytes:
    """Write a table as CSV: its columns by name, then its rows.

    The numbers are plain, `1234.5`, and a day is `2026-01-11`, so that any
    program can read them. The totals are left out, since the next program
    would take them for a row.
    """
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([_safe(column.name) for column in table.columns])
    writer.writerows([_plain_text(value) for value in row] for row in values.rows)
    # Without the mark at the start, Excel reads the file as another alphabet.
    return b"\xef\xbb\xbf" + out.getvalue().encode()


def _plain_text(value: WorkedOut) -> str:
    match value:
        case None:
            return ""
        case CellError():
            return value.code
        case bool():
            return "TRUE" if value else "FALSE"
        case int() | float():
            return f"{value:.15g}"
        case str():
            return _safe(value)


def _safe(text: str) -> str:
    """Keep a text from being run as a formula by the program that opens the file.

    A program set to a country that writes 1,5 for a half starts a new cell
    at each semicolon, so what stands behind one is looked at too.
    """
    return ";".join(map(_safe_cell, text.split(";")))


def _safe_cell(text: str) -> str:
    """Put a quote in front of a text that starts like a formula.

    A stranger's text could else send your rows to an address. A text such as
    `+47 123` or `-` holds only a number or a dash, so it stays.
    """
    if text[:1] in ("=", "@", "\t", "\r"):
        return "'" + text
    if text[:1] in ("+", "-") and any(each not in _IN_NUMBERS for each in text[1:]):
        return "'" + text
    return text
