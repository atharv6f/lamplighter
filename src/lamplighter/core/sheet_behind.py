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
from lamplighter.core.sheet_values import TableGrid, row_cells, shown_value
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
    """What is behind a number: what it is worked out from, and the source."""

    name: str
    value: str
    parts: tuple[PartOfNumber, ...]
    came_from: tuple[CameFrom, ...]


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


@dataclass(frozen=True)
class _Search:
    """Asks the calculator, in one go, for the number and for the rows it counts.

    Which rows a rule such as `">5"` fits is asked of the calculator too, one
    row at a time, so the rows shown are the ones that were counted.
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
        rows = [
            (*cells, *(Formula(f"={self._counts(grid, call, at)}") for call in calls))
            for at, cells in enumerate(row_cells(self.table, grid.text), 1)
        ]
        found = await grid.worked_out(calculator, rows)
        if isinstance(found, Failure):
            return found
        filled, below = found
        width = len(self.table.columns)
        counted = [
            [at for at, row in enumerate(filled) if row[width + place] is True]
            for place in range(len(calls))
        ]
        parts = [*self._beside(filled)]
        for call, total, rows_of in zip(calls, totals, counted, strict=True):
            value = self._value_of(call, below[total])
            parts.append(self._part(call, value, rows_of, filled))
        value = worked_shown(
            shown_value(below[own], self.pressed.form),
            self.pressed.form,
            self.today.year,
        )
        return Behind(
            self.pressed.name, value, tuple(parts), came_from(self._used(counted))
        )

    def _row_number(self) -> int | None:
        return None if self.pressed.row is None else self.pressed.row + 1

    def _used(self, counted: Sequence[Sequence[int]]) -> Iterator[SheetRow]:
        """Give the rows whose source is the number's: its own, or those counted."""
        if self.pressed.row is not None:
            yield self.table.rows[self.pressed.row]
            return
        for at in sorted({at for rows in counted for at in rows}):
            yield self.table.rows[at]

    def _counts(self, grid: TableGrid, call: Call, row: int) -> str:
        """Write the question whether this row is one the function counts."""

        def cell(column: Named) -> str:
            return grid.text(Named(column.column), row)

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

    def _beside(self, filled: Sequence[Sequence[WorkedOut]]) -> Iterator[PartOfNumber]:
        """Give the cells of the number's own row that it is worked out from."""
        if self.pressed.row is None:
            return
        row = filled[self.pressed.row]
        named = dict.fromkeys(
            each.column for each in columns_in(self.tree) if not each.whole
        )
        for at, column in enumerate(self.table.columns):
            if column.part_id in named:
                value = shown_value(row[at], column.form)
                yield PartOfNumber(
                    column.name, cell_shown(value, column, self.today.year)
                )

    def _value_of(self, call: Call, value: WorkedOut) -> str:
        about = _about(call)
        form = CellForm("number")
        if about is not None and not call.name.startswith("COUNT"):
            form = self._column(about.column).form
        return worked_shown(shown_value(value, form), form, self.today.year)

    def _column(self, part_id: str) -> SheetColumn:
        gone = SheetColumn(part_id, "?")
        return next((c for c in self.table.columns if c.part_id == part_id), gone)

    def _part(
        self,
        call: Call,
        value: str,
        counted: Sequence[int],
        filled: Sequence[Sequence[WorkedOut]],
    ) -> PartOfNumber:
        places = self._places_shown(call)
        rows = tuple(
            RowBehind(
                self.table.rows[at].part_id,
                tuple(self._cell_shown(filled[at][place], place) for place in places),
            )
            for at in counted[:MOST_ROWS_SHOWN]
        )
        return PartOfNumber(
            call_words(call, self.table.names()),
            value,
            rows,
            len(counted),
            tuple(self.table.columns[place].name for place in places),
        )

    def _cell_shown(self, value: WorkedOut, place: int) -> str:
        column = self.table.columns[place]
        value = shown_value(value, column.form)
        return cell_shown(value, column, self.today.year, sign=False)

    def _places_shown(self, call: Call) -> list[int]:
        """Choose the few columns to show of a row, with the one counted last.

        A column a rule asks about says the same in each row, so it's left out.
        """
        about = _about(call)
        ruled = {column.column for column, _ in _rules(call)}
        others = [
            at
            for at, column in enumerate(self.table.columns)
            if column.part_id not in ruled
            and (about is None or column.part_id != about.column)
        ]
        # What names the row comes first, then its day, then the rest.
        order = {"text": 0, "date": 1, "choice": 2}
        others.sort(
            key=lambda at: order.get(self.table.columns[at].form.type, len(order))
        )
        last = [
            at
            for at, column in enumerate(self.table.columns)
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


def call_words(call: Call, names: Mapping[str, str]) -> str:
    """Say in words what a function gives: `Total of Amount, What for is Meals`.

    One that has no plain words is written as the formula it is.
    """
    word = _WORDS.get(call.name)
    rules = [(column, _plain_rule(rule)) for column, rule in _rules(call)]
    if word is None or any(rule is None for _, rule in rules):
        return shown_formula(call, names).removeprefix("=")
    about = _about(call)
    said = word if about is None else f"{word} {names.get(about.column, '?')}"
    fits = (f"{names.get(column.column, '?')} is {rule}" for column, rule in rules)
    return ", ".join((said, *fits))


def _plain_rule(rule: Node) -> str | None:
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
