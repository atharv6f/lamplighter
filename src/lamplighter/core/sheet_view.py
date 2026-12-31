"""Gives a sheet as the app shows it: every value as you read it."""

from lamplighter.core.sheet import AMOUNTS, CellForm, SheetFilter, SheetTable
from lamplighter.core.sheet_filter import Showing
from lamplighter.core.sheet_marks import row_colors
from lamplighter.core.sheet_shown import cell_shown, shown, worked_shown
from lamplighter.core.sheet_values import TableValues
from lamplighter.ports import CellError, JsonValue, WorkedOut

# More rows make a page slow to open and are not read one by one. The page
# says how many are left out, and a file has them all.
MOST_ROWS_IN_VIEW = 5_000


def table_view(
    table: SheetTable, values: TableValues, seen: Showing, this_year: int
) -> dict[str, JsonValue]:
    """Give one table with its columns, numbers, totals and the rows that show.

    The app draws it as it is, so nothing is worked out or written there.
    """
    filters = {each.column: each for each in table.filters}

    def value(text: str, worked: WorkedOut, form: CellForm) -> dict[str, JsonValue]:
        said: dict[str, JsonValue] = {"text": text}
        if isinstance(worked, CellError):
            said["wrong"] = True
        elif form.type == "date" and isinstance(worked, str):
            # A field for a day takes it in this form only.
            said["day"] = worked
        return said

    def alone(worked: WorkedOut, form: CellForm) -> dict[str, JsonValue]:
        return value(worked_shown(worked, form, this_year), worked, form)

    def total(part_id: str, form: CellForm) -> dict[str, JsonValue]:
        whole = alone(values.totals[part_id], form)
        if part_id not in seen.totals:
            return whole
        # What shows comes to this, and beside it stands the whole.
        return {**alone(seen.totals[part_id], form), "of": whole["text"]}

    columns: list[JsonValue] = [
        {
            "id": column.part_id,
            "name": column.name,
            "type": column.form.type,
            "choices": list(column.form.choices),
            "right": column.form.type in AMOUNTS,
            "worked": column.formula is not None,
            "total": None
            if column.total is None
            else total(column.part_id, column.form),
            "filter": filter_view(filters.get(column.part_id), column.form, this_year),
        }
        for column in table.columns
    ]
    numbers: list[JsonValue] = [
        {
            "id": number.part_id,
            "name": number.name,
            "value": alone(values.numbers[number.part_id], number.form),
        }
        for number in table.numbers
    ]
    marks: list[JsonValue] = [
        {"id": mark.part_id, "name": mark.name, "color": mark.color}
        for mark in table.marks
    ]
    colors = row_colors(table, values.marks)
    rows: list[JsonValue] = [
        {
            "id": table.rows[at].part_id,
            "mark": colors[at],
            "own_mark": table.rows[at].mark is not None,
            "cells": [
                value(cell_shown(cell, column, this_year, False), cell, column.form)
                for cell, column in zip(values.rows[at], table.columns, strict=True)
            ],
        }
        for at in seen.rows[:MOST_ROWS_IN_VIEW]
    ]
    return {
        "id": table.part_id,
        "name": table.name,
        "note": table.note,
        "columns": columns,
        "numbers": numbers,
        "marks": marks,
        "rows": rows,
        "rows_left": len(seen.rows) - len(rows),
        "rows_hidden": len(table.rows) - len(seen.rows),
        "sort": None
        if table.sort is None
        else {"column": table.sort.column, "down": table.sort.down},
        "why_not": values.why_not,
    }


def filter_view(
    kept: SheetFilter | None, form: CellForm, this_year: int
) -> dict[str, JsonValue] | None:
    """Give a column's filter: its values for the fields, and as you read them."""
    if kept is None:
        return None

    def end(value: float | str | None) -> dict[str, JsonValue] | None:
        if value is None:
            return None
        return {"value": value, "text": shown(value, form, this_year)}

    return {
        "is": None if kept.one_of is None else list(kept.one_of),
        "from": end(kept.low),
        "to": end(kept.high),
        "during": kept.during,
    }
