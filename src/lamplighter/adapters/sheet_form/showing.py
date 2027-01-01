"""Writes a sheet for a model: as it would write it, or with ids and values."""

import json
from collections.abc import Iterator, Mapping, Sequence

from lamplighter.adapters.sheet_form.reading import MARK_OF_ROW, MOST_ROWS_SHOWN, SOURCE
from lamplighter.adapters.sheet_form.view import view_written
from lamplighter.core.sheet import (
    NO_MARK,
    CellForm,
    SheetColumn,
    SheetMark,
    SheetNumber,
    SheetRow,
    SheetTable,
    form_settings,
)
from lamplighter.core.sheet_filter import Showing
from lamplighter.core.sheet_formula import (
    BadFormula,
    read_saved_formula,
    shown_formula,
)
from lamplighter.core.sheet_marks import is_marked, row_colors
from lamplighter.core.sheet_shown import cell_shown, worked_shown
from lamplighter.core.sheet_values import TableValues, cell_text
from lamplighter.ports import JsonValue, WorkedOut


def formula_text(formula: str, names: Mapping[str, str], in_row: bool) -> str:
    """Give a saved formula with the columns' names."""
    tree = read_saved_formula(formula, in_row)
    return formula if isinstance(tree, BadFormula) else shown_formula(tree, names)


def column_written(
    column: SheetColumn, names: Mapping[str, str]
) -> dict[str, JsonValue]:
    """Give a column as a model writes it."""
    said: dict[str, JsonValue] = {"name": column.name, **form_settings(column.form)}
    if column.key:
        said["key"] = True
    if column.formula is not None:
        said["formula"] = formula_text(column.formula, names, in_row=True)
    if column.total is not None:
        said["total"] = formula_text(column.total, names, in_row=False)
    return said


def number_written(
    number: SheetNumber, names: Mapping[str, str]
) -> dict[str, JsonValue]:
    """Give a number above the table as a model writes it."""
    formula = formula_text(number.formula, names, in_row=False)
    return {"name": number.name, **form_settings(number.form), "formula": formula}


def mark_written(mark: SheetMark, names: Mapping[str, str]) -> dict[str, JsonValue]:
    """Give a mark as a model writes it."""
    formula = formula_text(mark.formula, names, in_row=True)
    return {"name": mark.name, "color": mark.color, "formula": formula}


def row_written(row: SheetRow, columns: Sequence[SheetColumn]) -> dict[str, JsonValue]:
    """Give a row as a model writes it, without the cells that are worked out."""
    said = {
        column.name: row.cells[column.part_id]
        for column in columns
        if column.formula is None and row.cells.get(column.part_id) is not None
    }
    if row.source is not None:
        said[SOURCE] = {row.source.kind: row.source.title}
    if row.mark is not None:
        said[MARK_OF_ROW] = row.mark
    return said


def part_written(table: SheetTable, part_id: str) -> str:
    """Give one part under a table as a model writes it."""
    names = table.names_in_formulas()
    return _json(
        {
            **{c.part_id: column_written(c, names) for c in table.columns},
            **{n.part_id: number_written(n, names) for n in table.numbers},
            **{m.part_id: mark_written(m, names) for m in table.marks},
            **{
                row.part_id: row_written(row, table.columns)
                for row in table.rows
                if row.part_id == part_id
            },
        }[part_id]
    )


def row_label(table: SheetTable, row: SheetRow, this_year: int) -> str:
    """Give the few words that name a row: its key, or what it holds first."""
    named = [column for column in table.columns if column.key] or table.columns
    said = [
        cell_shown(cell, column, this_year)
        for column in named
        for cell in (cell_text(row.cells.get(column.part_id)),)
        if cell is not None
    ]
    keyed = any(column.key for column in table.columns)
    return ", ".join(said if keyed else said[:1])


def table_written(table: SheetTable) -> str:
    """Give a table as a model writes it, with each row on a line of its own."""
    names = table.names_in_formulas()
    # On one line, as a read shows it, so that a change finds the words it copied.
    looked_at = view_written(table)
    pieces = [
        f'"name": {_json(table.name)}',
        *([f'"note": {_json(table.note)}'] if table.note else []),
        _listed("columns", [column_written(each, names) for each in table.columns]),
        *(
            [
                _listed(
                    "numbers", [number_written(each, names) for each in table.numbers]
                )
            ]
            if table.numbers
            else []
        ),
        *(
            [_listed("marks", [mark_written(each, names) for each in table.marks])]
            if table.marks
            else []
        ),
        *([_json(looked_at)[1:-1]] if looked_at else []),
        _listed("rows", [row_written(each, table.columns) for each in table.rows]),
    ]
    return "{" + ",\n".join(pieces) + "}"


def tables_written(tables: Sequence[SheetTable]) -> str:
    """Give a whole sheet as a model writes it. One table stands alone."""
    if len(tables) == 1:
        return table_written(tables[0])
    return '{"tables": [' + ",\n".join(map(table_written, tables)) + "]}"


def table_shown(
    table: SheetTable,
    values: TableValues,
    seen: Showing,
    this_year: int,
    first: int = 0,
) -> str:
    """Give a table with its ids and what its formulas come to.

    `first` is the first row to show, and at most 100 are.
    """
    names = table.names_in_formulas()
    note = f": {table.note}" if table.note else ""
    lines = [f"Table {table.part_id} {table.name}{note}"]
    if values.why_not is not None:
        lines.append(
            f"Its formulas couldn't be worked out now. {values.why_not}"
            " What was typed is all here."
        )
    lines.append("Columns:")
    for column in table.columns:
        said = _json(column_written(column, names))
        total = values.totals.get(column.part_id)
        comes_to = _comes_to(total, column.form, this_year) if column.total else ""
        lines.append(f"{column.part_id} {said}{comes_to}")
    if table.numbers:
        lines.append("Numbers above the table:")
    for number in table.numbers:
        said = _json(number_written(number, names))
        value = values.numbers.get(number.part_id)
        lines.append(
            f"{number.part_id} {said}{_comes_to(value, number.form, this_year)}"
        )
    if table.marks:
        lines.append("Marks of its rows:")
    for mark in table.marks:
        said = _json(mark_written(mark, names))
        lines.append(f"{mark.part_id} {said}{_true_in(values, mark)}")
    if table.filters or table.sort is not None:
        # With the table's id, or a change names the last column, which stands above.
        said = _json(view_written(table))
        lines.append(f"How the rows of {table.part_id} are looked at: {said}")
    lines += _hidden_told(table, seen, this_year)
    lines += _rows_shown(table, values, this_year, first)
    return "\n".join(lines)


def _hidden_told(table: SheetTable, seen: Showing, this_year: int) -> Iterator[str]:
    """Say how many rows the filters hide, and what the others come to."""
    if not table.filters:
        return
    count = rows_counted(len(table.rows))
    yield f"the filter shows {len(seen.rows)} of {count}, and none is taken out"
    for column in table.columns:
        if column.part_id in seen.totals:
            value = worked_shown(seen.totals[column.part_id], column.form, this_year)
            yield f"the total of {column.name} in those: {value or 'nothing'}"


def results_shown(
    table: SheetTable, values: TableValues, seen: Showing, this_year: int
) -> Iterator[str]:
    """Give each number, each total and each mark with what it comes to."""
    for number in table.numbers:
        value = worked_shown(values.numbers[number.part_id], number.form, this_year)
        yield f"{number.name}: {value or 'nothing'}"
    for column in table.columns:
        if column.total is not None:
            value = worked_shown(values.totals[column.part_id], column.form, this_year)
            yield f"the total of {column.name}: {value or 'nothing'}"
    for mark in table.marks:
        yield f"the mark {mark.name}:{_true_in(values, mark)}"
    yield from _hidden_told(table, seen, this_year)


def _rows_shown(
    table: SheetTable, values: TableValues, this_year: int, first: int
) -> Iterator[str]:
    count = len(table.rows)
    if not count:
        yield "There are no rows yet."
        return
    end = min(count, first + MOST_ROWS_SHOWN)
    which = f"{first + 1} to {end} of {count}"
    yield f"Rows {which}, each with its cells in the order of the columns:"
    colors = row_colors(table, values.marks)
    for row, cells, color in zip(
        table.rows[first:end], values.rows[first:end], colors[first:end], strict=True
    ):
        written = [
            _cell(value, column, this_year)
            for value, column in zip(cells, table.columns, strict=True)
        ]
        source = row.source
        told = "" if source is None else f" from {_json({source.kind: source.title})}"
        marked = "" if color is None else f" marked {color}"
        if row.mark == NO_MARK:
            marked = " never marked"
        yield f"{row.part_id} {_json(written)}{told}{marked}"
    if end < count:
        left = f"{count - end} more rows"
        yield f"{left}. Read the part {table.rows[end].part_id} to go on from there."


def _true_in(values: TableValues, mark: SheetMark) -> str:
    answers = values.marks.get(mark.part_id)
    if answers is None:
        return " wasn't worked out"
    return f" true in {rows_counted(sum(map(is_marked, answers)))}"


def rows_counted(rows: int) -> str:
    """Say how many rows there are."""
    return "1 row" if rows == 1 else f"{rows} rows"


def _cell(value: WorkedOut, column: SheetColumn, this_year: int) -> JsonValue:
    """Give a cell as it was written, or as it reads when it is worked out."""
    if column.formula is None and isinstance(value, None | bool | int | float | str):
        return value
    return worked_shown(value, column.form, this_year)


def _comes_to(value: WorkedOut, form: CellForm, this_year: int) -> str:
    return f" comes to {worked_shown(value, form, this_year) or 'nothing'}"


def _listed(name: str, values: Sequence[Mapping[str, JsonValue]]) -> str:
    if not values:
        return f'"{name}": []'
    return f'"{name}": [\n' + ",\n".join(map(_json, values)) + "]"


def _json(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False)
