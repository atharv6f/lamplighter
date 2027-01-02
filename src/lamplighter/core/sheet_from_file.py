"""Makes a sheet of an Excel or CSV file: the text a model would write for it.

The rows are copied by code, so none is lost or changed on the way, however
many there are. The formulas come along when columns' names can say them
exactly. What can't come along is told, so nobody has to find it out.
"""

import json
import re
from collections import ChainMap, defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from lamplighter.core.artifact_tabs import MOST_TABS
from lamplighter.core.cell_refs import (
    Area,
    InNames,
    Place,
    column_letters,
    in_names,
    same_in_each_row,
)
from lamplighter.core.cell_types import as_text, cell_value, column_form
from lamplighter.core.sheet import MOST_COLUMNS, MOST_ROWS, CellForm, form_settings
from lamplighter.core.sheet_formula import (
    BadFormula,
    columns_added_up,
    plain_name,
    read_formula,
)
from lamplighter.core.sheet_functions import OF_WHAT_SHOWS
from lamplighter.core.tab_shape import (
    MOST_NAME_CHARS,
    FoundTable,
    RowCells,
    Rows,
    one_line,
    own_name,
    tables_in,
)
from lamplighter.ports import (
    JsonObject,
    JsonValue,
    ReadCell,
    ReadTab,
    ReadWorkbook,
)

_PLAIN = {number - 100: name for name, number in OF_WHAT_SHOWS.items()}
_SUBTOTAL = re.compile(r"\bSUBTOTAL\(\s*((?:10)?[1-9]|1?1[01])\s*,", re.IGNORECASE)

# More rows with a formula under a table are rows of it, and no totals.
_MOST_UNDER = 20
_MOST_PLACES_TOLD = 5
# A summary holds a few sums. More than these are a table of formulas.
_MOST_SUMS = 50
# How many ways the formulas of one column may be written and still say the same.
_MOST_WAYS = 20
# A file of more is a form or a drawing made of cells, and no tables.
_MOST_TABLES = 50
NO_TABLE = "There is no table in it that code can copy. Read it, and write the sheet."
TOO_LARGE = (
    f"It is too large for a sheet, which holds up to {MOST_ROWS} rows and"
    f" {MOST_COLUMNS} columns in a table, and {_MOST_TABLES} tables."
)
_TOTALS = ("", "total", "totals", "sum")
_NOTES = "Notes"
_NO_NAME = "Table"
# A summary beside a table is a name and a number, or a number under its name.
_MOST_WIDE_SUMMARY = 2
_ONE_THING = re.compile(r"[\d.]+|[A-Z][A-Z.]*\([^()]*\)")


@dataclass(frozen=True, slots=True)
class SheetText:
    """A sheet as a model writes one, and what of the file is not in it.

    `tabs` has the tabs of a file with several, each as its name and how many of the
    tables are in it, in their order.
    """

    text: str
    left_out: tuple[str, ...]
    tabs: tuple[tuple[str, int], ...] = ()


@dataclass(slots=True)
class _Told:
    """What didn't come along as it was, by the places it stood in."""

    as_values: list[str] = field(default_factory=list[str])
    without_answer: list[str] = field(default_factory=list[str])
    written_in: list[str] = field(default_factory=list[str])

    def lines(self) -> Iterator[str]:
        """Say each kind once, as a whole sentence."""
        if self.as_values:
            yield (
                f"{_places(self.as_values)}: the formulas there came along as the"
                " values they had, because column names can't say them."
            )
        if self.without_answer:
            yield (
                f"{_places(self.without_answer)}: these cells are empty, because"
                " they showed an error or the file holds no answer. Totals leave"
                " them out."
            )
        if self.written_in:
            yield (
                f"{_places(self.written_in)}: the numbers there are written into the"
                " formulas that used them."
            )


def _places(places: Sequence[str]) -> str:
    unique = list(dict.fromkeys(places))
    more = len(unique) - _MOST_PLACES_TOLD
    said = ", ".join(unique[:_MOST_PLACES_TOLD])
    return f"{said} and {more} more" if more > 0 else said


def sheet_from_workbook(book: ReadWorkbook, name: str) -> SheetText | str:
    """Give the sheet a file makes, or why it makes none, as words for a model.

    `name` is the file's, without its ending.
    """
    told = _Told()
    notes: list[JsonValue] = []
    names: set[str] = set()
    made: list[tuple[ReadTab, str, list[tuple[str, _TableMaker]]]] = []
    tabs = [tab for tab in book.tabs if tab.cells]
    if not tabs:
        return NO_TABLE
    found_in = [(tab, tables_in(tab.cells)) for tab in tabs]
    if not _fits([found for _, tables in found_in for found in tables]):
        return TOO_LARGE
    for tab, tables_found in found_in:
        # A file's only tab is mostly called Sheet1, which says nothing.
        called = one_line(tab.name if len(tabs) > 1 else _own(tab.name, name))
        called = called or one_line(name) or _NO_NAME
        where = f"{called} " if len(tabs) > 1 else ""
        held = _tab_cells(tab)
        makers = [_TableMaker(held, each, told, where, notes) for each in tables_found]
        main = max(makers, key=lambda maker: len(maker.cells))
        named: list[tuple[str, _TableMaker]] = []
        for maker in makers:
            if not main.takes(maker):
                table_name = own_name(called, names)
                names.add(plain_name(table_name))
                named.append((table_name, maker))
        made.append((tab, where, named))
    _see_each_other(made)
    tables: list[JsonObject] = []
    for tab, where, named in made:
        tables += [maker.table(name) for name, maker in named]
        notes += _notes(tab, where)
    in_tabs = [(named[0][0], len(named)) for _, _, named in made]
    if notes:
        in_tabs.append((own_name(_NOTES, names), 1))
        columns: list[JsonValue] = [{"name": "Where"}, {"name": "Note"}]
        tables.append(
            {"name": own_name(_NOTES, names), "columns": columns, "rows": notes}
        )
    left_out = list(told.lines())
    if notes:
        left_out.append(
            "The notes on cells, and texts round a table, are in a table of their own."
        )
    if book.not_cells:
        left_out.append(f"Not brought along: {', '.join(book.not_cells)}.")
    text = json.dumps({"tables": tables}, ensure_ascii=False)
    is_split = 1 < len(in_tabs) <= MOST_TABS
    return SheetText(text, tuple(left_out), tuple(in_tabs) if is_split else ())


def _see_each_other(
    made: Sequence[tuple[ReadTab, str, Sequence[tuple[str, "_TableMaker"]]]],
) -> None:
    """Let a formula of one tab use the tables of the others."""
    makers = [(tab, name, maker) for tab, _, named in made for name, maker in named]
    # A total that uses another tab was no total before, but one more row.
    for tab, _, maker in makers:
        maker.elsewhere = _areas(makers, but=tab)
    for _, _, maker in makers:
        maker.rows, maker.under, maker.area = maker.split()
    texts = {
        f"{name}!{maker.found.names[at]}"
        for _, name, maker in makers
        for at, form in maker.forms.items()
        if form.type == "text"
    }
    uses: dict[str, set[str]] = defaultdict(set)
    for tab, name, maker in makers:
        maker.area = replace(maker.area, elsewhere=_areas(makers, but=tab))
        maker.links = _Links(name, uses, texts)


def _areas(
    makers: Sequence[tuple[ReadTab, str, "_TableMaker"]], but: ReadTab
) -> dict[str, list[tuple[str, Area]]]:
    """Give the tables of every tab but one, by the tab's name in small letters."""
    found: dict[str, list[tuple[str, Area]]] = defaultdict(list)
    for tab, name, maker in makers:
        if tab is not but:
            found[tab.name.casefold()].append((name, maker.area))
    return dict(found)


def _fits(tables: Sequence[FoundTable]) -> bool:
    return len(tables) <= _MOST_TABLES and all(
        len(table.names) <= MOST_COLUMNS and len(table.rows) <= MOST_ROWS
        for table in tables
    )


def _own(tab: str, file: str) -> str:
    return file if plain_name(tab).rstrip("0123456789 ") in ("sheet", "") else tab


def _notes(tab: ReadTab, where: str) -> list[JsonValue]:
    return [
        _note(f"{where}{column_letters(note.column)}{note.row}", note.text)
        for note in tab.notes
    ]


def _note(where: str, text: str) -> JsonValue:
    """Give a row of the notes. A tab's name can start with = as well as a text."""
    return {"Where": as_text(where), "Note": as_text(text)}


@dataclass(frozen=True, slots=True)
class _TabCells:
    """A tab, with what every formula of it is looked up in, worked out once.

    `filled` has each column's rows that hold something, and `numbers` each
    typed number, such as a rate at the top that every row's formula uses.
    """

    tab: ReadTab
    filled: Mapping[int, Sequence[int]]
    numbers: dict[Place, str]


def _tab_cells(tab: ReadTab) -> _TabCells:
    filled: dict[int, list[int]] = defaultdict(list)
    numbers: dict[Place, str] = {}
    for cell in sorted(tab.cells, key=lambda each: each.row):
        filled[cell.column].append(cell.row)
        if _is_typed_number(cell):
            numbers[cell.row, cell.column] = _in_formula(repr(cell.value))
    return _TabCells(tab, filled, numbers)


@dataclass(frozen=True, slots=True)
class _Links:
    """Which tables use which, for the table called `name`.

    `texts` are the columns of all tables that hold texts, which no sum takes.
    """

    name: str
    uses: dict[str, set[str]]
    texts: AbstractSet[str]

    def can_use(self, tables: Collection[str]) -> bool:
        """Say whether these can be used: none of them uses this one, by any way.

        A sheet reads one table after the other, and has no two that use each other.
        """
        left, seen = [*tables], set[str]()
        while left:
            each = left.pop()
            if each == self.name:
                return False
            if each not in seen:
                seen.add(each)
                left += self.uses[each]
        return True


@dataclass(slots=True)
class _TableMaker:
    """Makes one table of a sheet from the cells it was found in."""

    held: _TabCells
    found: FoundTable
    told: _Told
    where: str
    notes: list[JsonValue]
    cells: list[ReadCell] = field(init=False)
    rows: Rows = field(init=False)
    under: Rows = field(init=False)
    area: Area = field(init=False)
    elsewhere: Mapping[str, Sequence[tuple[str, Area]]] = field(
        default_factory=dict[str, Sequence[tuple[str, Area]]]
    )
    links: _Links | None = None
    forms: dict[int, CellForm] = field(default_factory=dict[int, CellForm])
    # The formulas above that became numbers, so the note leaves them out.
    numbered: set[Place] = field(default_factory=set[Place])
    beside: list[tuple[str, ReadCell]] = field(
        default_factory=list[tuple[str, ReadCell]]
    )

    def __post_init__(self) -> None:
        """Split the rows from what stands under them."""
        found = self.found
        places = {*found.above, *found.rows, found.header}
        self.cells = [
            cell
            for cell in self.held.tab.cells
            if cell.column in found.names and cell.row in places
        ]
        self.rows, self.under, self.area = self.split()

    def takes(self, other: "_TableMaker") -> bool:
        """Take in a small table beside this one that only sums this one up."""
        if other is self or len(other.found.names) > _MOST_WIDE_SUMMARY:
            return False
        texts = {
            (cell.row, cell.column): _shown(cell)
            for cell in other.cells
            if _is_typed_text(cell)
        }
        sums = [cell for cell in other.cells if cell.formula is not None]
        if not 1 <= len(sums) <= _MOST_SUMS or len(sums) + len(texts) != len(
            other.cells
        ):
            return False
        if any(self._said(cell, self.area, None) is None for cell in sums):
            return False
        for cell in sums:
            left, above = (cell.row, cell.column - 1), (cell.row - 1, cell.column)
            label = texts.pop(left, "") or texts.pop(above, "")
            self.beside.append((label, cell))
        self.notes += [
            _note(f"{self.where}beside the table", text) for text in texts.values()
        ]
        return True

    def table(self, name: str) -> JsonObject:
        """Give the table as a model writes one."""
        rows, under, area = self.rows, self.under, self.area
        # A name is cut at the length a column's may have, and kept whole here.
        self.notes += [
            _note(self._place(cell), _shown(cell))
            for cell in self.cells
            if cell.row == self.found.header and len(_shown(cell)) > MOST_NAME_CHARS
        ]
        numbers = self._numbers_above(area)
        totals = self._totals(under, area, numbers)
        formulas = self._formulas(rows, area)
        columns: list[JsonValue] = []
        for at, called in self.found.names.items():
            column = {"name": called, **form_settings(self.forms[at])}
            if at in formulas:
                column["formula"] = formulas[at]
            if at in totals:
                column["total"] = totals[at]
            columns.append(column)
        return {
            "name": name,
            "note": self._note(),
            "columns": columns,
            "numbers": numbers,
            "rows": [
                self._row(cells, formulas.keys()) for cells in rows.values() if cells
            ],
        }

    def _place(self, cell: ReadCell) -> str:
        return f"{self.where}{column_letters(cell.column)}{cell.row}"

    # --- the rows, and what stands under them

    def split(self) -> tuple[Rows, Rows, Area]:
        """Split the rows from those under them that add them up.

        They start at the first row with a formula over all rows above it. All
        from there on must be formulas over the rows, or single numbers, or
        everything is a row.
        """
        rows = self.found.rows
        places = list(rows)
        for count in range(max(1, len(places) - _MOST_UNDER), len(places)):
            if not any(cell.formula for cell in rows[places[count]].values()):
                continue
            above = {at: rows[at] for at in places[:count]}
            under = {at: rows[at] for at in places[count:]}
            self._set_forms(above)
            area = self._area(above)
            first = under[places[count]].values()
            if not any(self._is_over_rows(cell, area) for cell in first):
                continue
            known = self._worked_out(under, area)
            if known is not None:
                return above, under, replace(area, known=self._and(known))
            break
        self._set_forms(rows)
        return rows, {}, self._area(rows)

    def _set_forms(self, rows: Rows) -> None:
        for at in self.found.names:
            held = [cells[at] for cells in rows.values() if at in cells]
            worked_out = bool(held) and all(cell.formula for cell in held)
            self.forms[at] = column_form(held, worked_out)

    def _area(self, rows: Rows) -> Area:
        header = self.found.header
        texts_only = all(
            isinstance(cell.value, str) for cell in self.cells if cell.row == header
        )
        return Area(
            columns=self.found.names,
            rows=tuple(rows),
            header=header if texts_only else None,
            filled=self.held.filled,
            tables=self.held.tab.tables,
            known=self.held.numbers,
            elsewhere=self.elsewhere,
        )

    def _is_over_rows(self, cell: ReadCell, area: Area) -> bool:
        said = self._said(cell, area, None)
        return said is not None and "[" in said.text

    def _and(self, found: dict[Place, str]) -> Mapping[Place, str]:
        """Give what stands for the cells in `found`, and for the typed numbers."""
        # A chain copies nothing, and a tab can hold half a million numbers.
        return ChainMap(found, self.held.numbers)

    def _worked_out(self, under: Rows, area: Area) -> dict[Place, str] | None:
        """Give each formula under the rows in names, or None when one can't be.

        One may use those before it, as a total uses the tax over it.
        """
        found: dict[Place, str] = {}
        with_found = replace(area, known=self._and(found))
        for cells in under.values():
            texts = [cell for cell in cells.values() if _is_typed_text(cell)]
            numbers = [cell for cell in cells.values() if _is_typed_number(cell)]
            formulas = [cell for cell in cells.values() if cell.formula]
            plain = len(texts) + len(numbers) + len(formulas) == len(cells)
            if not plain or len(texts) > 1 or (numbers and len(cells) > 2):
                return None
            for cell in formulas:
                said = self._said(cell, with_found, None)
                if said is None:
                    return None
                found[cell.row, cell.column] = _in_formula(said.text[1:])
        return found

    def _said(self, cell: ReadCell, area: Area, row: int | None) -> InNames | None:
        """Give a cell's formula in names, once the sheet would take it."""
        if cell.formula is None:
            return None
        formula = self._of_all_rows(cell.formula, area) if row is None else cell.formula
        said = in_names(formula, area, row)
        if said is None:
            return None
        names = {name: name for name in self.found.names.values()}
        beside = _names_beside(area) if said.tables else {}
        tree = read_formula(said.text, names, row is not None, beside)
        if isinstance(tree, BadFormula):
            return None
        added = columns_added_up(tree)
        # Excel counts texts as nothing in a sum, and a sheet refuses that.
        texts = {
            self.found.names[at]
            for at, form in self.forms.items()
            if form.type == "text"
        }
        if self.links is not None and said.tables:
            texts |= self.links.texts
            if not self.links.can_use(said.tables):
                return None
        return None if added & texts else said

    def _of_all_rows(self, formula: str, area: Area) -> str:
        """Write Excel's total of the rows that show as the plain one.

        A sheet has no `SUBTOTAL`: its totals follow its filter by themselves.
        """
        rows = (self.found.rows[at].values() for at in area.rows)
        # Excel leaves out the subtotals among the rows, and a plain sum would
        # count them once more.
        if any(_SUBTOTAL.search(cell.formula or "") for row in rows for cell in row):
            return formula
        return _SUBTOTAL.sub(lambda found: f"{_PLAIN[int(found[1]) % 100]}(", formula)

    # --- the numbers above and under the rows

    def _numbers_above(self, area: Area) -> list[JsonValue]:
        """Give the formulas above and beside that work something out of the rows."""
        numbers: list[JsonValue] = []
        above = [
            (_label(cells), cell)
            for cells in self.found.above.values()
            for cell in cells.values()
            if cell.formula is not None
        ]
        for label, cell in (*above, *self.beside):
            said = self._said(cell, area, None) if len(numbers) < _MOST_SUMS else None
            if said is None:
                self.told.as_values.append(self._place(cell))
                continue
            self._used(said)
            self.numbered.add((cell.row, cell.column))
            self._add_number(numbers, label, cell, said.text)
        return numbers

    def _totals(
        self, under: Rows, area: Area, numbers: list[JsonValue]
    ) -> dict[int, str]:
        """Give the columns' totals, and add what else is under them to `numbers`."""
        totals: dict[int, str] = {}
        for cells in under.values():
            label = _label(cells)
            if all(map(_is_typed_text, cells.values())):
                self.notes.append(
                    _note(
                        f"{self.where}under the table",
                        " ".join(map(_shown, cells.values())),
                    )
                )
            for at, cell in cells.items():
                if _is_typed_text(cell):
                    continue
                said = self._said(cell, area, None)
                formula = f"={cell.value!r}" if said is None else said.text
                own = f"[{self.found.names[at]}]"
                is_total = (
                    label.casefold().rstrip(":") in _TOTALS
                    and at not in totals
                    and formula.count("[") == formula.count(own) == 1
                )
                if said is not None:
                    self._used(said)
                if is_total:
                    totals[at] = formula
                else:
                    of = self.found.names[at] if len(cells) > 2 else ""
                    self._add_number(numbers, f"{label} {of}", cell, formula)
        return totals

    def _add_number(
        self, numbers: list[JsonValue], name: str, cell: ReadCell, formula: str
    ) -> None:
        taken = {
            plain_name(str(number["name"]))
            for number in numbers
            if isinstance(number, Mapping)
        }
        called = own_name(one_line(name) or "Total", taken)
        form = form_settings(column_form([cell], worked_out=True))
        numbers.append({"name": called, **form, "formula": formula})

    def _used(self, said: InNames) -> None:
        if self.links is not None:
            self.links.uses[self.links.name] |= said.tables
        self.told.written_in += [
            f"{self.where}{column_letters(column)}{row}"
            for row, column in said.used
            if (row, column) in self.held.numbers
        ]

    def _note(self) -> str:
        """Give the texts above the table, or put them with the notes when long."""
        lines = [line for row in self.found.above.values() if (line := self._line(row))]
        note = ". ".join(lines)
        if len(note) <= MOST_NAME_CHARS:
            return note
        self.notes += [_note(f"{self.where}above the table", line) for line in lines]
        return ""

    def _line(self, cells: RowCells) -> str:
        """Give what a row above says, unless all of it is in a number already."""
        left = [
            cell
            for cell in cells.values()
            if cell.value is not None and (cell.row, cell.column) not in self.numbered
        ]
        if len(left) < len(cells) and [_shown(cell) for cell in left] == [
            _label(cells)
        ]:
            return ""
        return " ".join(map(_shown, left))

    # --- the rows

    def _formulas(self, rows: Rows, area: Area) -> dict[int, str]:
        """Give the formula of each column that has the same one in every row."""
        found: dict[int, str] = {}
        for at in self.found.names:
            held = {row: cells[at] for row, cells in rows.items() if at in cells}
            worked_out = [cell for cell in held.values() if cell.formula]
            if not worked_out:
                continue
            said = self._same(held, area) if len(held) == len(rows) else None
            if said is not None:
                self._used(said)
                found[at] = said.text
            elif len(worked_out) == len(held):
                name = self.found.names[at]
                self.told.as_values.append(f"{self.where}the column {name}")
            else:
                self.told.as_values += map(self._place, worked_out)
        return found

    def _same(self, held: Mapping[int, ReadCell], area: Area) -> InNames | None:
        """Give what every formula of a column says, or None when they differ."""
        first: InNames | None = None
        marks: set[str] = set()
        for row, cell in held.items():
            mark = same_in_each_row(cell.formula or "", row)
            if mark in marks:
                continue
            marks.add(mark)
            if len(marks) > _MOST_WAYS:
                return None
            said = self._said(cell, area, row)
            if said is None or (first is not None and said.text != first.text):
                return None
            first = first or said
        return first

    def _row(self, cells: RowCells, worked_out: Collection[int]) -> JsonObject:
        row: dict[str, JsonValue] = {}
        for at, cell in cells.items():
            if at in worked_out:
                continue
            if cell.value is None:
                self.told.without_answer.append(self._place(cell))
                continue
            row[self.found.names[at]] = cell_value(cell, self.forms[at])
        return row


def _names_beside(area: Area) -> dict[str, str]:
    """Give each column of the other tabs' tables, each name by itself."""
    return {
        f"{table}!{name}": f"{table}!{name}"
        for tables in area.elsewhere.values()
        for table, other in tables
        for name in other.columns.values()
    }


def _in_formula(text: str) -> str:
    """Give what stands for a cell in a formula, in brackets unless it is one thing."""
    return text if _ONE_THING.fullmatch(text) else f"({text})"


def _is_typed_number(cell: ReadCell) -> bool:
    return (
        cell.formula is None
        and isinstance(cell.value, int | float)
        and not isinstance(cell.value, bool)
    )


def _label(cells: RowCells) -> str:
    """Give the text that stands beside the numbers of a row."""
    texts = [cell.value for cell in cells.values() if _is_typed_text(cell)]
    return one_line(texts[0]) if texts else ""


def _is_typed_text(cell: ReadCell) -> bool:
    return cell.formula is None and isinstance(cell.value, str)


def _shown(cell: ReadCell) -> str:
    if "%" in cell.format and isinstance(cell.value, int | float):
        return f"{cell.value * 100:g}%"
    return " ".join(str(cell.value).split())
