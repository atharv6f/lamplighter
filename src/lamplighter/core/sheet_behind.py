"""Finds what is behind a number of a sheet: the rows it counts, and their source."""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.core.sheet import (
    CellForm,
    RowSource,
    SheetColumn,
    SheetRow,
    SheetTable,
    SourceKind,
)
from lamplighter.core.sheet_formula import (
    BadFormula,
    Call,
    Named,
    Node,
    Plain,
    calls_in,
    columns_in,
    read_saved_formula,
    shown_formula,
)
from lamplighter.core.sheet_shown import cell_shown, shown, worked_shown
from lamplighter.core.sheet_values import Cells, TableGrid, shown_value
from lamplighter.ports import Failure, Formula, SheetCalculator, WorkedOut

# More would not be read in a small card. How many there are is said.
MOST_ROWS_SHOWN = 50
_COLUMNS_SHOWN = 3

_WORDS = {
    "SUM": "Total of",
    "SUMIF": "Total of",
    "SUMIFS": "Total of",
    "AVERAGE": "Average of",
    "AVERAGEIF": "Average of",
    "AVERAGEIFS": "Average of",
    "MAX": "Largest",
    "MAXIFS": "Largest",
    "MIN": "Smallest",
    "MINIFS": "Smallest",
    "COUNT": "Count of",
    "COUNTA": "Count of",
    "COUNTIF": "Count",
    "COUNTIFS": "Count",
    "MEDIAN": "Median of",
}
# These are about the values that are numbers, and pass over the others.
_OF_NUMBERS = frozenset(
    ("SUM", "SUMIF", "SUMIFS", "AVERAGE", "AVERAGEIF", "AVERAGEIFS")
    + ("MIN", "MINIFS", "MAX", "MAXIFS", "COUNT", "MEDIAN", "PRODUCT")
    + ("STDEV.S", "STDEV.P", "VAR.S", "VAR.P", "LARGE", "SMALL")
    + ("PERCENTILE.INC", "QUARTILE.INC")
)
# A text that is compared as it stands. One that starts with a sign is a rule
# such as `>5`, and one with a star or a question mark stands for many.
_SIGNS = ("<", ">", "=")
_STANDS_FOR_MANY = ("*", "?", "~")


@dataclass(frozen=True, slots=True)
class RowBehind:
    """A row a number counts: its id, and a few of its cells as you read them."""

    part_id: str
    cells: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PartOfNumber:
    """One thing a number is worked out from: a cell beside it, or rows.

    `count` is how many rows there are, and `rows` the first of them. `columns`
    are the names of the columns whose cells a row has.
    """

    words: str
    value: str
    rows: tuple[RowBehind, ...] = ()
    count: int = 0
    columns: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CameFrom:
    """How many different things of one kind the rows came from, and the first ones."""

    kind: SourceKind
    count: int
    titles: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Behind:
    """What is behind a number: what it is worked out from, and the source.

    `other_tables` are the ids of the tables beside its own whose rows it counts.
    """

    name: str
    value: str
    parts: tuple[PartOfNumber, ...]
    came_from: tuple[CameFrom, ...]
    other_tables: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Pressed:
    """The number pressed: its name and form, its formula, and its row if it has one."""

    name: str
    form: CellForm
    formula: str | None
    row: int | None
    column: str | None = None


async def behind(
    calculator: SheetCalculator, table: SheetTable, pressed: str, today: date
) -> Behind | None | Failure:
    """Say what is behind a number, a column's total or a cell, by its id.

    A cell's id is its row's and its column's with a dot between. It gives
    None for what is not in the table.
    """
    found = _find(table, pressed)
    if found is None:
        return None
    if found.formula is None:
        return _typed(table, found, today)
    tree = read_saved_formula(found.formula, in_row=found.row is not None)
    if isinstance(tree, BadFormula):
        return None
    return await _Search(table, found, tree, today).run(calculator)


def _find(table: SheetTable, pressed: str) -> _Pressed | None:
    for number in table.numbers:
        if number.part_id == pressed:
            return _Pressed(number.name, number.form, number.formula, None)
    first, _, second = pressed.partition(".")
    column = next((c for c in table.columns if c.part_id == (second or first)), None)
    if column is None:
        return None
    if not second:
        if column.total is None:
            return None
        return _Pressed(column.name, column.form, column.total, None)
    row = next((at for at, r in enumerate(table.rows) if r.part_id == first), None)
    if row is None:
        return None
    return _Pressed(column.name, column.form, column.formula, row, column.part_id)


def _typed(table: SheetTable, pressed: _Pressed, today: date) -> Behind:
    """Give what is behind a cell that was written and not worked out: its source."""
    assert pressed.row is not None and pressed.column is not None
    row = table.rows[pressed.row]
    saved = row.cells.get(pressed.column)
    value = saved if isinstance(saved, bool | int | float | str) else None
    text = shown(value, pressed.form, today.year)
    return Behind(pressed.name, text, (), came_from([row]))


@dataclass(frozen=True, slots=True)
class _Counted:
    """The rows a function counts, by their places in their table, and all its cells."""

    table: SheetTable
    cells: Cells
    places: Sequence[int]


def _column_of(table: SheetTable, part_id: str) -> SheetColumn:
    gone = SheetColumn(part_id, "?")
    return next((c for c in table.columns if c.part_id == part_id), gone)


@dataclass(frozen=True)
class _Search:
    """Asks the calculator, in one go, for the number and for the rows it counts.

    Which rows a rule such as `">5"` fits is asked of the calculator too, one
    row at a time, so the rows shown are the ones that were counted. They may be
    rows of another table, which a function takes its columns from.
    """

    table: SheetTable
    pressed: _Pressed
    tree: Node
    today: date

    async def run(self, calculator: SheetCalculator) -> Behind | Failure:
        """Work it all out, and put it in words."""
        grid = TableGrid(self.table, self.today)
        calls = tuple(calls_in(self.tree))
        own = grid.below(grid.text(self.tree, self._row_number()))
        totals = [grid.below(grid.text(call, self._row_number())) for call in calls]
        tables = [self._table_of(call) for call in calls]
        asked = [
            [
                Formula(f"={self._counts(grid, call, table, row)}")
                for row in range(1, len(table.rows) + 1)
            ]
            for call, table in zip(calls, tables, strict=True)
        ]
        found = await grid.worked_out(calculator, asked)
        if isinstance(found, Failure):
            return found
        counted = [
            _Counted(
                table,
                found.rows[table.part_id],
                [at for at, answer in enumerate(answers) if answer is True],
            )
            for table, answers in zip(tables, found.asked, strict=True)
        ]
        own_cells = self._own_cells(found.rows[self.table.part_id])
        parts = [PartOfNumber(name, text) for name, text in own_cells.values()]
        said = {part_id: text for part_id, (_, text) in own_cells.items()}
        for call, total, rows in zip(calls, totals, counted, strict=True):
            value = self._value_of(call, rows.table, found.below[total])
            parts.append(self._part(call, value, rows, said))
        value = worked_shown(
            shown_value(found.below[own], self.pressed.form),
            self.pressed.form,
            self.today.year,
        )
        others = (each.part_id for each in tables if each is not self.table)
        return Behind(
            self.pressed.name,
            value,
            tuple(parts),
            came_from(self._used(counted)),
            tuple(dict.fromkeys(others)),
        )

    def _row_number(self) -> int | None:
        return None if self.pressed.row is None else self.pressed.row + 1

    def _table_of(self, call: Call) -> SheetTable:
        """Give the table a function takes its columns from."""
        named = {each.column for each in columns_in(call) if each.whole}
        for table in self.table.beside.values():
            if any(column.part_id in named for column in table.columns):
                return table
        return self.table

    def _used(self, counted: Sequence[_Counted]) -> Iterator[SheetRow]:
        """Give the rows whose source is the number's: its own, or those counted.

        A cell's own row says where it came from, and so do rows of other tables.
        """
        if self.pressed.row is not None:
            yield self.table.rows[self.pressed.row]
            counted = [each for each in counted if each.table is not self.table]
        places: dict[str, set[int]] = {}
        for each in counted:
            places.setdefault(each.table.part_id, set()).update(each.places)
        tables = {each.table.part_id: each.table for each in counted}
        for part_id, table in tables.items():
            for at in sorted(places[part_id]):
                yield table.rows[at]

    def _counts(self, grid: TableGrid, call: Call, table: SheetTable, row: int) -> str:
        """Write the question whether this row is one the function counts."""

        def cell(column: Named) -> str:
            return grid.text(Named(column.column), row, table.part_id)

        rules = "".join(
            f",{cell(column)}:{cell(column)},{grid.text(rule, self._row_number())}"
            for column, rule in _rules(call)
        )
        asked = [f"COUNTIFS({rules[1:]})>0"] if rules else []
        about = _about(call)
        if about is not None and call.name in _OF_NUMBERS:
            asked.append(f"ISNUMBER({cell(about)})")
        elif about is not None:
            asked.append(f"NOT(ISBLANK({cell(about)}))")
        if about is not None and call.name in ("MAX", "MIN"):
            only = grid.place_below(grid.below(grid.text(call, None)))
            asked.append(f"{cell(about)}={only}")
        return f"AND({','.join(asked)})"

    def _own_cells(self, filled: Cells) -> dict[str, tuple[str, str]]:
        """Give the cells of the number's own row that it is worked out from.

        Each is the column's name and what the cell says, by the column's id.
        """
        if self.pressed.row is None:
            return {}
        row = filled[self.pressed.row]
        named = dict.fromkeys(
            each.column for each in columns_in(self.tree) if not each.whole
        )
        return {
            column.part_id: (
                column.name,
                cell_shown(shown_value(row[at], column.form), column, self.today.year),
            )
            for at, column in enumerate(self.table.columns)
            if column.part_id in named
        }

    def _value_of(self, call: Call, table: SheetTable, value: WorkedOut) -> str:
        about = _about(call)
        form = CellForm("number")
        if about is not None and not call.name.startswith("COUNT"):
            form = _column_of(table, about.column).form
        return worked_shown(shown_value(value, form), form, self.today.year)

    def _part(
        self, call: Call, value: str, counted: _Counted, said: Mapping[str, str]
    ) -> PartOfNumber:
        """Say one function in words, with the rows it counts.

        `said` is what the cells of the number's own row say, by their columns' ids.
        """
        table = counted.table
        places = self._places_shown(call, table)
        rows = tuple(
            RowBehind(
                table.rows[at].part_id,
                tuple(
                    self._cell_shown(counted.cells[at][place], table.columns[place])
                    for place in places
                ),
            )
            for at in counted.places[:MOST_ROWS_SHOWN]
        )
        names = self.table.names_in_formulas()
        return PartOfNumber(
            call_words(call, names, said),
            value,
            rows,
            len(counted.places),
            tuple(table.columns[place].name for place in places),
        )

    def _cell_shown(self, value: WorkedOut, column: SheetColumn) -> str:
        value = shown_value(value, column.form)
        return cell_shown(value, column, self.today.year, sign=False)

    def _places_shown(self, call: Call, table: SheetTable) -> list[int]:
        """Choose the few columns to show of a row, with the one counted last.

        A column a rule asks about says the same in each row, so it's left out.
        """
        about = _about(call)
        ruled = {column.column for column, _ in _rules(call)}
        others = [
            at
            for at, column in enumerate(table.columns)
            if column.part_id not in ruled
            and (about is None or column.part_id != about.column)
        ]
        # What names the row comes first, then its day, then the rest.
        order = {"text": 0, "date": 1, "choice": 2}
        others.sort(key=lambda at: order.get(table.columns[at].form.type, len(order)))
        last = [
            at
            for at, column in enumerate(table.columns)
            if about is not None and column.part_id == about.column
        ]
        return others[: _COLUMNS_SHOWN - len(last)] + last


def _about(call: Call) -> Named | None:
    """Give the column a function gives a value of, or None for one that only counts."""
    columns = [each for each in call.inputs if isinstance(each, Named) and each.whole]
    match call.name:
        case "COUNTIF" | "COUNTIFS":
            return None
        case "SUMIF" | "AVERAGEIF":
            return columns[-1]
        case _:
            return columns[0]


def _rules(call: Call) -> Iterator[tuple[Named, Node]]:
    """Give each column a function has a rule for, with the rule."""
    match call.name:
        case "COUNTIF" | "SUMIF" | "AVERAGEIF":
            asked = call.inputs[:2]
        case "COUNTIFS":
            asked = call.inputs
        case "SUMIFS" | "AVERAGEIFS" | "MAXIFS" | "MINIFS":
            asked = call.inputs[1:]
        case _:
            return
    for column, rule in zip(asked[::2], asked[1::2], strict=True):
        if isinstance(column, Named):
            yield column, rule


def call_words(
    call: Call, names: Mapping[str, str], said: Mapping[str, str] | None = None
) -> str:
    """Say in words what a function gives: `Total of Amount, What for is Meals`.

    A column of another table is said with it: `Total of Amount in Costs`. `said` is
    what the cells of the formula's own row say. A function that has no plain words
    is written as the formula it is.
    """
    word = _WORDS.get(call.name)
    rules = [(column, _plain_rule(rule, said or {})) for column, rule in _rules(call)]
    if word is None or any(rule is None for _, rule in rules):
        return shown_formula(call, names).removeprefix("=")
    about = _about(call)
    named = [each for each in columns_in(call) if each.whole]
    table = names.get(named[0].column, "").rpartition("!")[0] if named else ""

    def name(column: Named) -> str:
        return names.get(column.column, "?").removeprefix(f"{table}!")

    first = word if about is None else f"{word} {name(about)}"
    first = f"{first} in {table}" if table else first
    return ", ".join((first, *(f"{name(column)} is {rule}" for column, rule in rules)))


def _plain_rule(rule: Node, said: Mapping[str, str]) -> str | None:
    if isinstance(rule, Named):
        return said.get(rule.column)
    if not isinstance(rule, Plain):
        return None
    text = rule.text
    if not text.startswith('"'):
        return text
    text = text[1:-1].replace('""', '"')
    if not text or text.startswith(_SIGNS) or any(s in text for s in _STANDS_FOR_MANY):
        return None
    return text


def came_from(rows: Sequence[SheetRow] | Iterator[SheetRow]) -> tuple[CameFrom, ...]:
    """Say what the rows came from, each thing once, the most common kind first."""
    kinds: dict[SourceKind, dict[RowSource, None]] = {}
    for row in rows:
        if row.source is not None:
            kinds.setdefault(row.source.kind, {})[row.source] = None
    found = [
        CameFrom(
            kind,
            len(sources),
            tuple(source.title for source in sources)[:MOST_ROWS_SHOWN],
        )
        for kind, sources in kinds.items()
    ]
    return tuple(sorted(found, key=lambda each: -each.count))
