"""What a model writes a sheet as, and how a change of it becomes edits."""

import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, replace
from datetime import date

from lamplighter.adapters.sheet_form.edits import table_edits
from lamplighter.adapters.sheet_form.faults import table_faults
from lamplighter.adapters.sheet_form.how_to import HOW_TO
from lamplighter.adapters.sheet_form.problems import (
    Problems,
    Unfit,
    as_list,
    as_object,
)
from lamplighter.adapters.sheet_form.reading import (
    TableReader,
    as_marks,
    is_color_alone,
    place_after,
    read_json,
    without_colors,
)
from lamplighter.adapters.sheet_form.rule import RowRule, read_rule
from lamplighter.adapters.sheet_form.showing import (
    mark_written,
    number_written,
    part_written,
    results_shown,
    row_label,
    table_shown,
    tables_written,
)
from lamplighter.adapters.sheet_form.view import is_view, with_view
from lamplighter.core.sheet import (
    MARK,
    NUMBER,
    TABLE,
    CellForm,
    SheetColumn,
    SheetMark,
    SheetNumber,
    SheetRow,
    SheetTable,
)
from lamplighter.core.sheet_beside import tables_elsewhere, tables_of
from lamplighter.core.sheet_filter import showing
from lamplighter.core.sheet_values import work_out, work_out_or_typed
from lamplighter.ports import (
    COLUMN,
    FIRST,
    LAST,
    ROW,
    AddPart,
    ArtifactAt,
    ArtifactEdit,
    ArtifactPart,
    ArtifactType,
    Failure,
    JsonObject,
    JsonValue,
    NewPartId,
    Place,
    SheetCalculator,
    Unreadable,
)

_WORDS = {TABLE: "table", COLUMN: "column", NUMBER: "number", MARK: "mark", ROW: "row"}
_BLANK_ROWS = 5
# The lists a text for more parts of a table may hold.
_PIECES = ("columns", "numbers", "marks", "rows")


@dataclass(frozen=True, slots=True)
class SheetForm:
    """The form of a sheet: JSON that a model writes, with formulas by column names.

    `today` gives the day it is for you, for `TODAY()` and for days that are
    shown without their year. A column's text may hold `set`, a rule that is
    run once over the rows, so the same text again runs it again.
    """

    calculator: SheetCalculator
    today: Callable[[], date]

    @property
    def type(self) -> ArtifactType:
        """The type this form is of."""
        return "sheet"

    @property
    def how_to(self) -> str:
        """What a model is told of how to write a sheet."""
        return HOW_TO

    def read(
        self, text: str, new_id: NewPartId, others: Sequence[ArtifactPart] = ()
    ) -> tuple[AddPart, ...] | Unreadable:
        """Give the parts of a new sheet."""
        elsewhere = tables_elsewhere(others, ())

        def read(problems: Problems) -> tuple[SheetTable, ...]:
            return _tables(read_json(text), (), elsewhere, new_id, problems)

        found = _read(read)
        if isinstance(found, Unreadable):
            # A model that wrote it wrong may not have read how to write one.
            return Unreadable((*found.problems, HOW_TO))
        # With nothing there before, every edit adds a part.
        edits = table_edits((), found, 0)
        return tuple(edit for edit in edits if isinstance(edit, AddPart))

    def blank(self, new_id: NewPartId) -> tuple[AddPart, ...]:
        """Give one table with a few columns and rows to type in."""
        columns = tuple(
            SheetColumn(new_id(), name, CellForm()) for name in ("A", "B", "C")
        )
        rows = tuple(SheetRow(new_id(), {}) for _ in range(_BLANK_ROWS))
        table = SheetTable(new_id(), "Table", columns=columns, rows=rows)
        edits = table_edits((), (table,), 0)
        return tuple(edit for edit in edits if isinstance(edit, AddPart))

    def scope(self, at: ArtifactAt, part_id: str | None) -> tuple[str, ...]:
        """Give a table with all under it, or the part alone. A cell's is its row."""
        if part_id is None:
            return tuple(part.part_id for part in at.parts)
        row_id = part_id.partition(".")[0]
        return tuple(
            part.part_id for part in at.parts if row_id in (part.part_id, part.parent)
        )

    def called(self, at: ArtifactAt, name: str) -> tuple[str, ...]:
        """Give the parts a name such as `row Noor` or `column Cost` is of."""
        return tuple(
            part_id
            for table in tables_of(at)
            for part_id, said in _names_in(table, self.today().year)
            if said.casefold() == name.casefold()
        )

    def carried(self, at: ArtifactAt, part_id: str) -> tuple[str, ...]:
        """Give the parts that go with this one: those a change of it may touch."""
        return self.scope(at, part_id)

    def written(self, at: ArtifactAt, scope: Sequence[str]) -> str:
        """Give the parts of a scope as a model writes them.

        A piece of a table has all its columns and numbers, or its rows would
        say little.
        """
        tables = tables_of(at)
        if tuple(scope) == self.scope(at, None):
            return tables_written(tables)
        only = _table_with(tables, scope[0]) if len(scope) == 1 else None
        if only is not None and only.part_id != scope[0]:
            return part_written(only, scope[0])
        pieces = [_piece(table, set(scope)) for table in tables]
        found = [piece for piece in pieces if piece is not None]
        return tables_written(found) if found else ""

    async def shown(self, at: ArtifactAt, part_id: str | None) -> str | Failure:
        """Give the sheet with its ids and worked-out values, up to 100 rows a table.

        A row that is asked for comes with the rows after it.
        """
        tables = tables_of(at)
        first = 0
        if part_id is not None:
            row_id = part_id.partition(".")[0]
            table = _table_with(tables, row_id)
            if table is None:
                return ""
            tables = (table,)
            places = [row.part_id for row in table.rows]
            first = places.index(row_id) if row_id in places else 0
        worked = await work_out_or_typed(self.calculator, tables, self.today())
        said = [
            table_shown(
                table,
                values,
                await showing(self.calculator, table, values, self.today()),
                self.today().year,
                first,
            )
            for table, values in zip(tables, worked, strict=True)
        ]
        return "\n\n".join(said) or "The sheet has no tables."

    async def rewrite(
        self, at: ArtifactAt, scope: Sequence[str], text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that make the parts of a scope say `text`."""
        tables = tables_of(at)
        elsewhere = tables_elsewhere(at.others, at.parts)
        rules: list[RowRule] = []

        def read(problems: Problems) -> tuple[SheetTable, ...]:
            value = read_json(text)
            if tuple(scope) == self.scope(at, None):
                return _tables(value, tables, elsewhere, new_id, problems)
            table = _table_with(tables, scope[0]) if scope else None
            if table is None:
                raise Unfit("That part is not in the sheet.")
            reader = TableReader(table, new_id, problems)
            if table.part_id == scope[0]:
                return _swapped(tables, reader.table(value))
            again, rule = _part_again(reader, scope[0], value)
            if rule is not None:
                rules.append(rule)
            return _swapped(tables, again)

        found = _read(read)
        if isinstance(found, Unreadable):
            return found
        for rule in rules:
            ruled = await rule.run(self.calculator, found, self.today())
            if isinstance(ruled, Unreadable | Failure):
                return ruled
            found = _swapped(found, ruled)
        return table_edits(tables, found, at.version)

    async def insert(
        self, at: ArtifactAt, place: Place, text: str, new_id: NewPartId
    ) -> tuple[ArtifactEdit, ...] | Unreadable | Failure:
        """Give the edits that add tables, or columns, numbers and rows to a table.

        A row whose key is there already is written over that row. What is no
        table and is put beside one goes into that table: a change can name
        only a part to put things after, and not one to put them in.
        """
        tables = tables_of(at)
        elsewhere = tables_elsewhere(at.others, at.parts)
        here_by_name = {table.name: table for table in tables}

        def read(problems: Problems) -> tuple[SheetTable, ...]:
            value = read_json(text)
            into = place
            if place.parent is None and tables and not _is_table(value):
                into = _inside(tables, place.after)
            if into.parent is None:
                more = _tables(
                    value, (), {**elsewhere, **here_by_name}, new_id, problems
                )
                ids = [table.part_id for table in tables]
                here = ids.index(place.after) + 1 if place.after in ids else None
                here = len(tables) if here is None else here
                return (*tables[:here], *more, *tables[here:])
            table = _table_with(tables, into.parent)
            if table is None or table.part_id != into.parent:
                raise Unfit("Only a table has parts under it.")
            reader = TableReader(table, new_id, problems)
            return _swapped(tables, _with_more(reader, into.after, value))

        found = _read(read)
        if isinstance(found, Unreadable):
            return found
        return table_edits(tables, found, at.version)

    def arranged(
        self,
        at: ArtifactAt,
        part: ArtifactPart,
        asked: JsonObject,
        new_id: NewPartId,
    ) -> tuple[ArtifactEdit, ...] | None:
        """Give None: nothing in it is laid out by hand."""
        return None

    def word(self, at: ArtifactAt, part: ArtifactPart) -> str:
        """Give the plain word for what a part is."""
        return _WORDS.get(part.kind, "part")

    def words(self, part: ArtifactPart) -> str:
        """Give nothing: the store takes them from the cells and the names."""
        return ""

    def label(self, at: ArtifactAt, part_id: str) -> str:
        """Give the name of a part. A row's is its key, or what it holds first."""
        row_id, _, column_id = part_id.partition(".")
        table = _table_with(tables_of(at), row_id)
        if table is None:
            return ""
        names = {
            table.part_id: table.name,
            **table.names(),
            **{number.part_id: number.name for number in table.numbers},
            **{mark.part_id: mark.name for mark in table.marks},
        }
        row = next((row for row in table.rows if row.part_id == row_id), None)
        if row is None:
            return names.get(row_id, "")
        label = row_label(table, row, self.today().year)
        return f"{names[column_id]} of {label}" if column_id in names else label

    async def faults(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give formulas with no answer, cells that don't fit, and equal keys."""
        found: list[str] = []
        for table in tables_of(at):
            values = await work_out(self.calculator, table, self.today())
            if isinstance(values, Failure):
                return values
            found += table_faults(table, values)
        return tuple(found)

    async def results(self, at: ArtifactAt) -> tuple[str, ...] | Failure:
        """Give each total and each number above a table, as you read it."""
        found: list[str] = []
        tables = tables_of(at)
        for table in tables:
            values = await work_out(self.calculator, table, self.today())
            if isinstance(values, Failure):
                return values
            of = f"{table.name}, " if len(tables) > 1 else ""
            seen = await showing(self.calculator, table, values, self.today())
            lines = results_shown(table, values, seen, self.today().year)
            found += [f"{of}{line}" for line in lines]
        return tuple(found)


def _names_in(table: SheetTable, this_year: int) -> Iterator[tuple[str, str]]:
    """Give each part of a table with what it is and its name, such as `row Noor`."""
    yield table.part_id, f"table {table.name}"
    for column in table.columns:
        yield column.part_id, f"column {column.name}"
    for number in table.numbers:
        yield number.part_id, f"number {number.name}"
    for mark in table.marks:
        yield mark.part_id, f"mark {mark.name}"
    if any(column.key for column in table.columns):
        for row in table.rows:
            label = row_label(table, row, this_year)
            # "row 3" can be the third one as well.
            if not label.isdigit():
                yield row.part_id, f"row {label}"


def _read(
    read: Callable[[Problems], tuple[SheetTable, ...]],
) -> tuple[SheetTable, ...] | Unreadable:
    """Run a reading, and give its tables or all that was wrong."""
    problems = Problems()
    try:
        tables = read(problems)
    except Unfit as unfit:
        return Unreadable((*problems.told(), str(unfit)))
    return Unreadable(problems.told()) if problems.found else tables


def _tables(
    value: JsonValue,
    known: Sequence[SheetTable],
    elsewhere: Mapping[str, SheetTable],
    new_id: NewPartId,
    problems: Problems,
) -> tuple[SheetTable, ...]:
    """Read a whole sheet: one table alone, or `tables` with a list of them.

    A table is the one there was by its name, or by being the only one. Its formulas
    can use the others of the text, and the tables `elsewhere`.
    """
    given = as_object(value, "A sheet")
    listed = as_list(given["tables"], "`tables`") if "tables" in given else [given]
    for name in given.keys() - {"tables"} if "tables" in given else ():
        problems.add(
            f"`{name[:40]}` can't stand beside `tables`. Put it in the table it is of."
        )
    left = {table.name: table for table in reversed(known)}
    before: list[SheetTable] = []
    for each in listed:
        name = as_object(each, "A table").get("name")
        old = left.pop(name, None) if isinstance(name, str) else None
        if old is None and len(known) == len(listed) == 1:
            old = known[0]
        before.append(old or SheetTable(new_id(), ""))
    read: dict[int, SheetTable] = {}
    for at in _in_order_of_use(listed):
        there = {**elsewhere, **{table.name: table for table in read.values()}}
        old = replace(before[at], beside=there)
        read[at] = TableReader(old, new_id, problems).table(listed[at])
    return tuple(read[at] for at in range(len(listed)))


def _in_order_of_use(listed: Sequence[JsonValue]) -> list[int]:
    """Give the places of tables in a text, each after those its formulas name.

    A budget may be written before the receipts it adds up.
    """
    names = [str(as_object(each, "A table").get("name")) for each in listed]
    named = [json.dumps(each, ensure_ascii=False) for each in listed]
    left = list(range(len(listed)))
    order: list[int] = []
    while left:
        ready = [
            at
            for at in left
            if not any(f"[{names[o]}!" in named[at] for o in left if o != at)
        ]
        # Two that name each other are read as they come, and the first is refused.
        order += ready or left[:1]
        left = [at for at in left if at not in order]
    return order


def _part_again(
    reader: TableReader, part_id: str, value: JsonValue
) -> tuple[SheetTable, RowRule | None]:
    """Read one part under a table anew."""
    table = reader.known
    for column in table.columns:
        if column.part_id == part_id:
            given = as_object(value, "A column")
            rest = {k: v for k, v in given.items() if k not in ("set", "where")}
            # With only a rule, the column stays as it is.
            again = reader.column_again(column, rest) if rest else table
            return again, read_rule(again, column.part_id, given, reader.problems)
    for number in table.numbers:
        if number.part_id == part_id:
            # What the text leaves out stays, as for a column.
            kept = number_written(number, table.names_in_formulas())
            given = {**kept, **as_object(value, "A number")}
            again = replace(reader.number(table, given), part_id=part_id)
            numbers = tuple(
                again if each.part_id == part_id else each for each in table.numbers
            )
            return replace(table, numbers=numbers), None
    for mark in table.marks:
        if mark.part_id == part_id:
            kept = mark_written(mark, table.names_in_formulas())
            given = {**kept, **as_object(value, "A mark")}
            again = replace(reader.mark(table, given), part_id=part_id)
            marks = tuple(
                again if each.part_id == part_id else each for each in table.marks
            )
            return replace(table, marks=marks), None
    row = next(row for row in table.rows if row.part_id == part_id)
    return reader.with_row(row, value), None


def _is_table(value: JsonValue) -> bool:
    """Say whether a text to add is whole tables, and not parts of one."""
    return isinstance(value, Mapping) and (
        "tables" in value or {"name", "columns"} <= value.keys()
    )


def _inside(tables: Sequence[SheetTable], after: str) -> Place:
    """Give the place in a table for what was put after it, or first or last."""
    if after == FIRST:
        return Place(tables[0].part_id, FIRST)
    ids = [table.part_id for table in tables]
    return Place(after if after in ids else ids[-1], LAST)


def _with_more(reader: TableReader, after: str, value: JsonValue) -> SheetTable:
    """Read parts to add to a table: lists of them by name, or rows alone.

    A model asked to show only some rows often adds a filter, as it would add a
    row. It means the table's own filter, which is then written anew. In the same way
    it adds a color, or none, to a row that is there.
    """
    table = reader.known
    if isinstance(value, Mapping) and is_view(table, value):
        return with_view(table, value, reader.problems)
    row = next((row for row in table.rows if row.part_id == after), None)
    if row is not None and is_color_alone(value):
        return reader.with_row(row, value)
    pieces: Mapping[str, JsonValue] = {"rows": value}
    if isinstance(value, Mapping):
        named = any(isinstance(value.get(name), list) for name in _PIECES)
        pieces = value if named else {reader.kind_alone(value, after): [value]}
    for name in pieces.keys() - set(_PIECES):
        reader.problems.add(
            f"More parts are {', '.join(_PIECES)}, and not {name[:40]}."
        )
    if "columns" in pieces:
        columns = as_list(pieces["columns"], "`columns`")
        table = reader.with_more_columns(table, columns, after)
    if "numbers" in pieces:
        more = reader.numbers(table, as_list(pieces["numbers"], "`numbers`"))
        table = _with_numbers(table, more, after)
    if "marks" in pieces:
        listed = as_list(pieces["marks"], "`marks`")
        marks = reader.marks(table, listed)
        # No marks at all are never added: they are what takes every color off.
        table = _with_marks(table, marks, after) if listed else without_colors(table)
    if "rows" in pieces:
        rows = as_list(pieces["rows"], "`rows`")
        table = reader.with_more_rows(rows, after, table)
    return table


def _with_numbers(
    table: SheetTable, more: Sequence[SheetNumber], after: str
) -> SheetTable:
    """Put numbers after one of the table's own, or first, or last."""
    again = {number.part_id for number in more}
    left = [number for number in table.numbers if number.part_id not in again]
    places = [number.part_id for number in left]
    here = place_after(places, after, table.columns)
    return replace(table, numbers=(*left[:here], *more, *left[here:]))


def _with_marks(table: SheetTable, more: Sequence[SheetMark], after: str) -> SheetTable:
    """Put marks after one of the table's own, or first, or last, over the others."""
    again = {mark.part_id for mark in more}
    left = [mark for mark in table.marks if mark.part_id not in again]
    here = place_after([mark.part_id for mark in left], after)
    return replace(table, marks=as_marks((*left[:here], *more, *left[here:])))


def _swapped(tables: Sequence[SheetTable], table: SheetTable) -> tuple[SheetTable, ...]:
    return tuple(table if each.part_id == table.part_id else each for each in tables)


def _piece(table: SheetTable, ids: AbstractSet[str]) -> SheetTable | None:
    """Give a table with only these of its rows, or None when none of it is meant."""
    parts = (table, *table.columns, *table.numbers, *table.marks, *table.rows)
    if not any(part.part_id in ids for part in parts):
        return None
    return replace(table, rows=tuple(r for r in table.rows if r.part_id in ids))


def _table_with(tables: Sequence[SheetTable], part_id: str) -> SheetTable | None:
    """Give the table that is this part, or that this part is under."""
    for table in tables:
        under = (*table.columns, *table.numbers, *table.marks, *table.rows)
        if table.part_id == part_id or any(each.part_id == part_id for each in under):
            return table
    return None
