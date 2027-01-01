"""Reads the JSON a model wrote for a sheet into tables, with what is wrong in it.

What the text names again keeps the id it has: a column, a number or a mark by
its name, and a row by its key columns. All else gets a new id.
"""

import json
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import chain
from typing import Literal, cast

from lamplighter.adapters.sheet_form.cells import WrongCell, read_cell
from lamplighter.adapters.sheet_form.problems import (
    Problems,
    Unfit,
    as_list,
    as_object,
)
from lamplighter.adapters.sheet_form.view import with_view
from lamplighter.core.sheet import (
    AMOUNTS,
    CELL_TYPES,
    MARK_COLORS,
    MOST_COLUMNS,
    MOST_DECIMALS,
    MOST_MARKS,
    MOST_ROWS,
    NO_MARK,
    SOURCE_KINDS,
    CellForm,
    CellType,
    MarkColor,
    RowSource,
    SheetColumn,
    SheetMark,
    SheetNumber,
    SheetRow,
    SheetTable,
    SourceKind,
    form_settings,
    is_color,
    is_currency,
    is_decimals,
)
from lamplighter.core.sheet_formula import (
    BadFormula,
    columns_added_up,
    plain_name,
    read_formula,
    read_saved_formula,
    saved_formula,
)
from lamplighter.ports import FIRST, JsonObject, JsonValue, NewPartId

SOURCE = "_from"
MARK_OF_ROW = "_mark"
# A row you type in the app is new, whatever its first cell says. A chat's row with a
# key that is there means that row.
NEW = "_new"
# A table of more rows is shown to a model in pieces, so it hasn't read them all.
MOST_ROWS_SHOWN = 100
_MOST_NAME_CHARS = 120

_FORM_KEYS = frozenset(["name", "type", "decimals", "currency", "choices"])
_COLUMN_KEYS = _FORM_KEYS | {"key", "formula", "total"}
# What the text of a column that is there may have as well, to change its rows.
_RULE_KEYS = frozenset({"set", "where"})
_NUMBER_KEYS = _FORM_KEYS | {"formula"}
_MARK_KEYS = frozenset(["name", "color", "formula"])
_TABLE_KEYS = frozenset(
    ["name", "note", "columns", "numbers", "marks", "rows", "filter", "sort"]
)


_COLOR_OF_NO_ROW = (
    f"A row's own color is written to the id of that row, one change for each:"
    f' write with part and text {{"{MARK_OF_ROW}": "yellow"}}, or null for none.'
)

# A formula whose own quotes end the JSON's text: after them something other
# than the next field, item or end follows.
_OPEN_FORMULA = re.compile(r'"=[^"\\\n]*"(?!\s*[,}\]])')
_QUOTES = (
    " A quote inside a formula ends the text there."
    ' Write it as \\", such as "=SUMIF([Kind],\\"Meals\\",[Amount])".'
)


def read_json(text: str) -> JsonValue:
    """Give the value a text holds, also when it stands in a block of code."""
    bare = text.strip()
    if bare.startswith("```"):
        bare = bare.partition("\n")[2].rstrip().removesuffix("```")
    try:
        return cast(
            JsonValue,
            json.loads(bare, parse_constant=_no_constant, object_pairs_hook=_each_once),
        )
    except (ValueError, RecursionError) as wrong:
        where = f" {wrong}." if isinstance(wrong, json.JSONDecodeError) else ""
        quotes = _QUOTES if _OPEN_FORMULA.search(bare) else ""
        raise Unfit(f"The text is not JSON.{where}{quotes}") from wrong


def _each_once(fields: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    """Give an object, or end the reading when it has a field twice.

    Only the last of the two would count, and nobody would be told of the other.
    """
    said = dict(fields)
    if len(said) < len(fields):
        names = [name for name, _ in fields]
        twice = next(name for name in names if names.count(name) > 1)
        raise Unfit(f'One object has "{twice[:40]}" twice. Write it once.')
    return said


def _no_constant(name: str) -> float:
    raise ValueError(f"{name} is no JSON")


def as_marks(marks: tuple[SheetMark, ...]) -> tuple[SheetMark, ...]:
    """Give the marks of a table, or end the reading when there are too many."""
    if len(marks) > MOST_MARKS:
        raise Unfit(f"A table has at most {MOST_MARKS} marks.")
    return marks


def without_colors(table: SheetTable) -> SheetTable:
    """Give the table with no mark, and with no row that keeps one of its own."""
    rows = tuple(replace(row, mark=None) for row in table.rows)
    return replace(table, marks=(), rows=rows)


def is_color_alone(value: JsonValue) -> bool:
    """Say whether the text of a row holds only its color, or that it has none."""
    return isinstance(value, Mapping) and set(value) == {MARK_OF_ROW}


def place_after(
    ids: Sequence[str],
    after: str,
    ahead: Sequence[SheetColumn | SheetNumber | SheetMark] = (),
) -> int:
    """Give the place in a list for what goes after one of it, or first or last.

    `ahead` are the table's parts that come before the whole list, so what goes
    after one of them is first in it.
    """
    if after == FIRST or any(part.part_id == after for part in ahead):
        return 0
    return ids.index(after) + 1 if after in ids else len(ids)


def key_of(cells: JsonObject, columns: Iterable[SheetColumn]) -> tuple[str, ...]:
    """Give what a row is found again by. It is empty when the row has no key."""
    kept = [cells.get(column.part_id) for column in columns if column.key]
    if all(cell is None for cell in kept):
        return ()
    return tuple("" if cell is None else plain_name(str(cell)) for cell in kept)


@dataclass(frozen=True, slots=True)
class SaidRow(SheetRow):
    """A row as a text has it. `says_mark` tells a mark taken off from one unsaid."""

    says_mark: bool = False


@dataclass
class TableReader:
    """Reads one table, or a piece of one, over the table as it is.

    `known` is a table with nothing in it for a new one.
    """

    known: SheetTable
    new_id: NewPartId
    problems: Problems

    def table(self, value: JsonValue) -> SheetTable:
        """Read a whole table. What the text says nothing of stays as it is."""
        given = as_object(value, "A table")
        self._only(given, _TABLE_KEYS, "A table")
        name = self._line(given.get("name", self.known.name), "A table's name")
        table = replace(
            self.known,
            name=name,
            note=self._line(given.get("note", self.known.note) or "", "A note", True),
        )
        if "columns" in given:
            columns = _typed(as_list(given["columns"], "`columns`"), given.get("rows"))
            table = self.with_columns(table, columns)
        if not table.columns:
            self.problems.add(f"The table {name} needs `columns`.")
        if "numbers" in given:
            numbers = as_list(given["numbers"] or [], "`numbers`")
            table = replace(table, numbers=self.numbers(table, numbers))
        table = replace(table, rows=self._refitted(table))
        if "marks" in given:
            table = self._with_marks(table, as_list(given["marks"] or [], "`marks`"))
        if given.get("rows") is not None:
            rows = as_list(given["rows"], "`rows`")
            full = replace(table, rows=self._all_rows(table, rows))
            if "columns" not in given:
                self._none_left_out(table, full)
            table = full
        return with_view(table, given, self.problems)

    def with_columns(
        self, table: SheetTable, values: Sequence[JsonValue]
    ) -> SheetTable:
        """Give the table with these columns and no other."""
        return self._columns_read(table, values, lambda read: read)

    def with_more_columns(
        self, table: SheetTable, values: Sequence[JsonValue], after: str
    ) -> SheetTable:
        """Give the table with columns added after one of its own, or last."""

        def among(read: tuple[SheetColumn, ...]) -> tuple[SheetColumn, ...]:
            again = {column.part_id for column in read}
            left = [each for each in table.columns if each.part_id not in again]
            here = place_after([each.part_id for each in left], after)
            return (*left[:here], *read, *left[here:])

        return self._columns_read(table, values, among)

    def _columns_read(
        self,
        table: SheetTable,
        values: Sequence[JsonValue],
        among: Callable[[tuple[SheetColumn, ...]], tuple[SheetColumn, ...]],
    ) -> SheetTable:
        """Read columns, and put them `among` the others before their formulas."""
        there = {plain_name(each.name): each for each in self.known.columns}
        named = [self._column_named(value) for value in values]
        columns = tuple(
            replace(column, part_id=old.part_id if old else self.new_id())
            for column, _ in named
            for old in (there.get(plain_name(column.name)),)
        )
        table = replace(table, columns=among(columns))
        if len(table.columns) > MOST_COLUMNS:
            raise Unfit(f"A table has at most {MOST_COLUMNS} columns.")
        self._no_twins([column.name for column in table.columns], "columns")
        for column, (_, given) in zip(columns, named, strict=True):
            whole = self._with_formulas(table, column, given)
            table = replace(table, columns=_swapped(table.columns, whole))
        return table

    def column_again(self, column: SheetColumn, given: JsonObject) -> SheetTable:
        """Give the known table with one of its columns changed.

        What the text leaves out stays. A column of amounts that got a new name
        and no type became one of texts, and every sum of it came to 0.
        """
        kept = {"name": column.name, "key": column.key, **form_settings(column.form)}
        written, given = self._column_named(
            {**kept, **given},
            _COLUMN_KEYS | _RULE_KEYS,
            " `set` takes a formula that changes every row.",
        )
        written = replace(written, part_id=column.part_id)
        table = replace(self.known, columns=_swapped(self.known.columns, written))
        self._no_twins([each.name for each in table.columns], "columns")
        written = self._with_formulas(table, written, given)
        if "formula" not in given:
            written = replace(written, formula=column.formula)
        if "total" not in given:
            written = replace(written, total=column.total)
        table = replace(table, columns=_swapped(table.columns, written))
        self._still_added_up(table, written)
        return replace(table, rows=self._refitted(table))

    def _still_added_up(self, table: SheetTable, column: SheetColumn) -> None:
        """Refuse a type of texts for a column that a formula adds up."""
        if column.form.type not in ("text", "choice"):
            return
        for name, formula, in_row in chain.from_iterable(
            map(_formulas_of, (table, *table.beside.values()))
        ):
            tree = read_saved_formula(formula, in_row) if formula else None
            if tree is None or isinstance(tree, BadFormula):
                continue
            if column.part_id in columns_added_up(tree):
                self.problems.add(
                    f"A formula of {name} adds up {column.name}, so its type stays "
                    "number, money or percent. Change that formula first."
                )
                return

    def _column_named(
        self,
        value: JsonValue,
        keys: frozenset[str] = _COLUMN_KEYS,
        hint: str = "",
    ) -> tuple[SheetColumn, JsonObject]:
        """Read all of a column but its formulas, which may name later columns.

        `keys` are what its text may have, and `hint` goes with a refusal of others.
        """
        given = {"name": value} if isinstance(value, str) else value
        given = as_object(given, "A column")
        self._only(given, keys, "A column", hint)
        name = self._line(given.get("name"), "A column's name")
        if any(sign in name for sign in "[]") or name.startswith(("@", "_")):
            self.problems.add(
                f"The column {name} can't have [ or ] in its name, "
                "or start with @ or _."
            )
        form = self._form(given, CellForm(), f"The column {name}")
        return SheetColumn("", name, form, key=given.get("key") is True), given

    def _with_formulas(
        self, table: SheetTable, column: SheetColumn, given: JsonObject
    ) -> SheetColumn:
        what = f"the column {column.name}"
        return replace(
            column,
            formula=self._formula(table, given.get("formula"), f"of {what}", True),
            total=self._formula(table, given.get("total"), f"for the total of {what}"),
        )

    def numbers(
        self, table: SheetTable, values: Sequence[JsonValue]
    ) -> tuple[SheetNumber, ...]:
        """Read the numbers that stand above a table with these columns."""
        there = {plain_name(each.name): each for each in self.known.numbers}
        columns = {column.name for column in table.columns}
        given = [each.get("name") for each in values if isinstance(each, Mapping)]
        names = {str(name) for name in (*given, *(n.name for n in table.numbers))}
        read = [self.number(table, value, names - columns) for value in values]
        self._no_twins([number.name for number in read], "numbers")
        return tuple(
            replace(number, part_id=old.part_id if old else self.new_id())
            for number in read
            for old in (there.get(plain_name(number.name)),)
        )

    def number(
        self, table: SheetTable, value: JsonValue, others: Collection[str] = ()
    ) -> SheetNumber:
        """Read one number. It has no id yet. `others` are the other numbers' names."""
        given = as_object(value, "A number")
        self._only(given, _NUMBER_KEYS, "A number")
        name = self._line(given.get("name"), "A number's name")
        form = self._form(given, CellForm("number"), f"The number {name}")
        written = given.get("formula")
        for other in others:
            if other != name and isinstance(written, str) and f"[{other}]" in written:
                self.problems.add(
                    f"The number {name} can't use the number {other}. Write out what "
                    "that one works out, such as SUM([Amount])*0.2."
                )
                return SheetNumber("", name, "", form)
        formula = self._formula(table, given.get("formula"), f"of the number {name}")
        if formula is None:
            self.problems.add(f"The number {name} needs a `formula`.")
        return SheetNumber("", name, formula or "", form)

    def _with_marks(self, table: SheetTable, values: Sequence[JsonValue]) -> SheetTable:
        """Give the table with these marks. With none, no row keeps its own either."""
        if values:
            return replace(table, marks=as_marks(self.marks(table, values)))
        return without_colors(table)

    def marks(
        self, table: SheetTable, values: Sequence[JsonValue]
    ) -> tuple[SheetMark, ...]:
        """Read marks for the rows of a table with these columns."""
        there = {plain_name(each.name): each for each in self.known.marks}
        read = [self.mark(table, value) for value in values]
        self._no_twins([mark.name for mark in read], "marks")
        return tuple(
            replace(mark, part_id=old.part_id if old else self.new_id())
            for mark in read
            for old in (there.get(plain_name(mark.name)),)
        )

    def mark(self, table: SheetTable, value: JsonValue) -> SheetMark:
        """Read one mark. It has no id yet."""
        given = as_object(value, "A mark")
        self._only(given, _MARK_KEYS, "A mark")
        name = self._line(given.get("name"), "A mark's name")
        color = self._color(given.get("color") or "yellow", f"The mark {name}")
        written = given.get("formula")
        formula = self._formula(table, written, f"of the mark {name}", True)
        if written in (None, ""):
            self.problems.add(
                f'The mark {name} needs a `formula`, such as "=[Amount]>100". To mark '
                f'one row alone, write {{"{MARK_OF_ROW}": "yellow"}} to that row.'
            )
        return SheetMark("", name, color or "yellow", formula or "")

    def _color(self, value: JsonValue, what: str) -> MarkColor | None:
        said = value.strip().lower() if isinstance(value, str) else value
        if is_color(said):
            return said
        self.problems.add(f"{what} has no color of {', '.join(MARK_COLORS)}.")
        return None

    def _all_rows(
        self, table: SheetTable, values: Sequence[JsonValue]
    ) -> tuple[SheetRow, ...]:
        """Read the rows as all there are. `table` holds the ones there were."""
        rows = _matched(table, self.rows(table, values), self.new_id)
        kept = {row.part_id for row in rows}
        gone = sum(row.part_id not in kept for row in table.rows)
        if gone and len(table.rows) > MOST_ROWS_SHOWN:
            self.problems.add(
                f"The table {table.name} has {len(table.rows)} rows, and this text "
                f"leaves out {gone} of them. Leave out `rows` to keep them all, and "
                "take rows out one by one."
            )
        return rows

    def _none_left_out(self, before: SheetTable, now: SheetTable) -> None:
        """Refuse a text with some of the rows and no columns.

        It is no whole table, so its rows are most likely the ones to change, and the
        others would be lost.
        """
        kept = {row.part_id for row in now.rows}
        gone = sum(row.part_id not in kept for row in before.rows)
        if gone:
            self.problems.add(
                f"This text leaves out {gone} of the rows of {before.name}. To change "
                "a row, write to its own id. To take one out, use remove. To have "
                "these rows alone, write the table with its `columns` too."
            )

    def rows(
        self, table: SheetTable, values: Sequence[JsonValue]
    ) -> tuple[SaidRow, ...]:
        """Read rows as the text has them, with no ids yet."""
        if len(values) > MOST_ROWS:
            raise Unfit(f"A table has at most {MOST_ROWS} rows.")
        columns = {plain_name(column.name): column for column in table.columns}
        return tuple(
            self.row(columns, value, f"Row {at}")
            for at, value in enumerate(values, start=1)
        )

    def kind_alone(self, value: JsonObject, after: str) -> str:
        """Say what one thing to add is: a column, a number, a mark or a row.

        Only a mark has a color. A row names the table's columns. What a formula
        reads tells a column from a number: a column's reads its own row, and a
        number's reads whole columns only.
        """
        names = {plain_name(column.name) for column in self.known.columns}
        if "color" in value and value.keys() <= _MARK_KEYS and "color" not in names:
            return "marks"
        if not value.keys() <= _COLUMN_KEYS or names & set(map(plain_name, value)):
            return "rows"
        if after in {number.part_id for number in self.known.numbers}:
            return "numbers"
        formula = value.get("formula")
        if value.keys() <= _NUMBER_KEYS and isinstance(formula, str):
            tree = read_formula(
                formula, self.known.ids(), False, self.known.ids_beside()
            )
            if not isinstance(tree, BadFormula):
                return "numbers"
        return "columns"

    def with_row(self, row: SheetRow, value: JsonValue) -> SheetTable:
        """Give the known table with one row written anew."""
        columns = {plain_name(column.name): column for column in self.known.columns}
        # What is wrong in one row is said without naming it: its reader has it
        # before them, and may be you with a cell you typed.
        said = self.row(columns, value)
        rows = tuple(
            _joined(row, said) if each.part_id == row.part_id else each
            for each in self.known.rows
        )
        return replace(self.known, rows=rows)

    def with_more_rows(
        self, values: Sequence[JsonValue], after: str, table: SheetTable
    ) -> SheetTable:
        """Give the table with rows added after a row, or last.

        What is put after a column or a number has no row to follow, so it goes last:
        a model that adds a sale to a log often names a column.

        One whose key is there already is written over that row instead, unless it
        says that it is new.
        """
        if any(map(is_color_alone, values)):
            # It would make an empty row, and the row that was meant stay as it is.
            raise Unfit(_COLOR_OF_NO_ROW)
        there = {key_of(row.cells, table.columns): row.part_id for row in table.rows}
        rows = {row.part_id: row for row in table.rows}
        more: dict[str, SheetRow] = {}
        for value, said in zip(values, self.rows(table, values), strict=True):
            key = key_of(said.cells, table.columns)
            is_new = isinstance(value, Mapping) and value.get(NEW) is True
            part_id = there.get(key) if key and not is_new else None
            if part_id is None:
                part_id = self.new_id()
                more[part_id] = replace(said, part_id=part_id)
                if key:
                    there[key] = part_id
            else:
                holds = rows if part_id in rows else more
                holds[part_id] = _joined(holds[part_id], said)
        ordered = list(rows.values())
        place = place_after([row.part_id for row in ordered], after)
        ordered[place:place] = more.values()
        if len(ordered) > MOST_ROWS:
            raise Unfit(f"A table has at most {MOST_ROWS} rows.")
        return replace(table, rows=tuple(ordered))

    def row(
        self, columns: Mapping[str, SheetColumn], value: JsonValue, what: str = ""
    ) -> SaidRow:
        """Read one row. An empty cell is None, and one not named is not there.

        `what` names the row among others.
        """
        where = f"{what}: " if what else ""
        cells: dict[str, JsonValue] = {}
        source, mark = None, None
        if isinstance(value, list | tuple):
            value = _by_name(value, columns.values(), what or "The row")
        given = as_object(value, "A row")
        for name, cell in given.items():
            if name == SOURCE:
                source = self._source(cell, where)
                continue
            if name == MARK_OF_ROW:
                mark = self._mark_of_row(cell, f"{where}`{MARK_OF_ROW}`")
                continue
            if name == NEW:
                continue
            column = columns.get(plain_name(name))
            if column is None:
                named = ", ".join(each.name for each in columns.values())
                self.problems.add(
                    f"{what or 'The row'} has a cell {name[:40]}, and there is no "
                    f"such column. The columns are {named}.{_no_chart(name)}"
                )
            elif column.formula is None:
                # A cell that is worked out is left aside: its formula says it.
                try:
                    cells[column.part_id] = read_cell(cell, column.form)
                except WrongCell as wrong:
                    self.problems.add(f"{where}{str(cell)[:40]} in {name} {wrong}")
        return SaidRow("", cells, source, mark, MARK_OF_ROW in given)

    def _mark_of_row(
        self, value: JsonValue, what: str
    ) -> MarkColor | Literal["none"] | None:
        """Read a row's own mark. Null takes it off, and "none" keeps all others off."""
        if value is None or value is False:
            return None
        if value == NO_MARK:
            return NO_MARK
        return self._color("yellow" if value is True else value, what)

    def _source(self, value: JsonValue, where: str) -> RowSource | None:
        if value is None:
            return None
        given = list(value.items()) if isinstance(value, Mapping) else []
        if len(given) != 1 or given[0][0] not in SOURCE_KINDS:
            kinds = ", ".join(SOURCE_KINDS)
            self.problems.add(
                f"{where}`{SOURCE}` is one of {kinds} with its title, such as "
                '{"email": "Your receipt"}.'
            )
            return None
        kind, title = given[0]
        # A title from outside may hold anything, and it is shown on one line.
        said = " ".join(str(title or "").split())[:_MOST_NAME_CHARS]
        return RowSource(cast(SourceKind, kind), said)

    def _refitted(self, table: SheetTable) -> tuple[SheetRow, ...]:
        """Give the rows there are, with cells made to fit columns of a new type.

        A cell that can't be is left as it is, and is told of after the save.
        """
        before = {column.part_id: column.form for column in self.known.columns}
        other = [
            column
            for column in table.columns
            if before.get(column.part_id, column.form) != column.form
        ]
        if not other:
            return table.rows
        return tuple(_refit(row, other) for row in table.rows)

    def _form(self, given: JsonObject, usual: CellForm, what: str) -> CellForm:
        kind = given.get("type") or usual.type
        if kind not in CELL_TYPES:
            self.problems.add(f"{what} has no type of {', '.join(CELL_TYPES)}.")
            return usual
        kind = cast(CellType, kind)
        decimals = given.get("decimals")
        if decimals is not None and not is_decimals(decimals):
            self.problems.add(f"{what}: `decimals` is from 0 to {MOST_DECIMALS}.")
            decimals = None
        currency = given.get("currency") or ""
        if not isinstance(currency, str) or not is_currency(currency):
            self.problems.add(f"{what}: `currency` is a sign or a code, such as $.")
            currency = ""
        choices = self._choices(given, what) if kind == "choice" else ()
        return CellForm(
            kind,
            decimals if kind in AMOUNTS else None,
            currency if kind == "money" else "",
            choices,
        )

    def _choices(self, given: JsonObject, what: str) -> tuple[str, ...]:
        said = given.get("choices")
        if not isinstance(said, list | tuple) or not said:
            self.problems.add(f"{what} needs `choices`, a list of texts.")
            return ()
        return tuple(self._line(each, "A choice") for each in said)

    def _formula(
        self, table: SheetTable, value: JsonValue, of: str, in_row: bool = False
    ) -> str | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str):
            self.problems.add(f"The formula {of} is not a text.")
            return None
        tree = read_formula(value, table.ids(), in_row, table.ids_beside())
        if isinstance(tree, BadFormula):
            self.problems.add(f"The formula {of}, {value[:80]}: {tree.why}")
            return None
        added = columns_added_up(tree)
        beside = [c for each in table.beside.values() for c in each.columns]
        for column in (*table.columns, *beside):
            if column.part_id in added and column.form.type in ("text", "choice"):
                self.problems.add(
                    f"The formula {of}, {value[:80]}, adds up {column.name}, whose "
                    f"type is {column.form.type}. Give that column the type number or "
                    "money."
                )
        return saved_formula(tree)

    def _line(self, value: JsonValue, what: str, may_be_empty: bool = False) -> str:
        text = " ".join(str(value).split()) if isinstance(value, str | int) else ""
        if not text and not may_be_empty:
            self.problems.add(f"{what} is missing.")
        if len(text) > _MOST_NAME_CHARS:
            self.problems.add(f"{what} is longer than {_MOST_NAME_CHARS} characters.")
        return text

    def _only(
        self, given: JsonObject, keys: frozenset[str], what: str, hint: str = ""
    ) -> None:
        for name in given.keys() - keys:
            self.problems.add(
                f"{what} has no `{name[:40]}`. It has {', '.join(sorted(keys))}."
                f"{hint}{_no_chart(name)}"
            )

    def _no_twins(self, names: Sequence[str], what: str) -> None:
        plain = list(map(plain_name, names))
        for at, name in enumerate(names):
            if plain[at] in plain[:at]:
                self.problems.add(f"Two {what} are called {name}.")


def _formulas_of(table: SheetTable) -> Iterator[tuple[str, str | None, bool]]:
    """Give each formula of a table with whose it is, and whether it is a row's."""
    for column in table.columns:
        yield column.name, column.formula, True
        yield column.name, column.total, False
    for number in table.numbers:
        yield number.name, number.formula, False
    for mark in table.marks:
        yield mark.name, mark.formula, True


def _no_chart(name: str) -> str:
    """Say where a chart goes, to a model that tries to put one in a sheet."""
    if "chart" not in name.casefold():
        return ""
    return " A sheet has no charts: make a page that reads this sheet and draws it."


def _typed(columns: Sequence[JsonValue], rows: JsonValue) -> Sequence[JsonValue]:
    """Give a column that says no type the type number, when its cells are numbers.

    Kept as text they would be left out of every sum.
    """
    held = rows if isinstance(rows, list | tuple) else ()

    def typed(at: int, column: JsonValue) -> JsonValue:
        given = {"name": column} if isinstance(column, str) else column
        if not isinstance(given, Mapping) or given.get("type") or given.get("formula"):
            return column
        cells = [
            row.get(str(given.get("name")))
            if isinstance(row, Mapping)
            else row[at]
            if isinstance(row, list | tuple) and at < len(row)
            else None
            for row in held
        ]
        said = [cell for cell in cells if cell is not None]
        if said and all(type(cell) in (int, float) for cell in said):
            return {**given, "type": "number"}
        return column

    return [typed(at, column) for at, column in enumerate(columns)]


def _by_name(
    cells: Sequence[JsonValue], columns: Iterable[SheetColumn], what: str
) -> JsonObject:
    """Give a row that is a bare list with its columns' names, by their order."""
    every = tuple(columns)
    written = tuple(column for column in every if column.formula is None)
    for taken in (every, written):
        if len(cells) == len(taken):
            return {
                column.name: cell for column, cell in zip(taken, cells, strict=True)
            }
    raise Unfit(
        f"{what} has {len(cells)} cells, and the table has {len(every)} columns. "
        "Write a row as an object, with a name for each cell."
    )


def _swapped(
    columns: Sequence[SheetColumn], column: SheetColumn
) -> tuple[SheetColumn, ...]:
    return tuple(column if each.part_id == column.part_id else each for each in columns)


def _refit(row: SheetRow, columns: Sequence[SheetColumn]) -> SheetRow:
    cells = dict(row.cells)
    for column in columns:
        try:
            cells[column.part_id] = read_cell(cells.get(column.part_id), column.form)
        except WrongCell:
            continue
    return replace(row, cells=cells)


def _joined(row: SheetRow, said: SaidRow) -> SheetRow:
    """Give a row with what was said of it. What nobody spoke of stays."""
    return SheetRow(
        row.part_id,
        {**row.cells, **said.cells},
        said.source or row.source,
        said.mark if said.says_mark else row.mark,
    )


def _matched(
    table: SheetTable, said: Sequence[SaidRow], new_id: NewPartId
) -> tuple[SheetRow, ...]:
    """Give the rows with ids: the row of the same key, or of the same cells.

    What is left takes the row that stood in its place, with all its cells
    written anew, since nothing says that it is about the same thing.
    """
    by_key: dict[tuple[str, ...], list[SheetRow]] = defaultdict(list)
    by_cells: dict[str, list[SheetRow]] = defaultdict(list)
    for row in reversed(table.rows):
        by_key[key_of(row.cells, table.columns)].append(row)
        by_cells[_cells_text(table, row)].append(row)
    found: list[SheetRow | None] = []
    for row in said:
        key = key_of(row.cells, table.columns)
        beside = by_key[key] if key else by_cells[_cells_text(table, row)]
        found.append(_joined(beside.pop(), row) if beside else None)
    taken = {row.part_id for row in found if row is not None}
    matched: list[SheetRow] = []
    for at, (row, there) in enumerate(zip(said, found, strict=True)):
        if there is None:
            old = table.rows[at] if at < len(table.rows) else None
            if (
                old is None
                or old.part_id in taken
                or key_of(old.cells, table.columns)
                or key_of(row.cells, table.columns)
            ):
                there = replace(row, part_id=new_id())
            else:
                there = replace(row, part_id=old.part_id)
        matched.append(there)
    return tuple(matched)


def _cells_text(table: SheetTable, row: SheetRow) -> str:
    kept = [
        row.cells.get(column.part_id)
        for column in table.columns
        if column.formula is None
    ]
    return json.dumps(kept)
