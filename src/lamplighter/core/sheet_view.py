"""Gives a sheet as the app shows it: every value as you read it."""

from lamplighter.core.sheet import AMOUNTS, CellForm, SheetTable
from lamplighter.core.sheet_marks import row_colors
from lamplighter.core.sheet_shown import cell_shown, worked_shown
from lamplighter.core.sheet_values import TableValues
from lamplighter.ports import CellError, JsonValue, WorkedOut

# More rows make a page slow to open and are not read one by one. The page
# says how many are left out, and a file has them all.
MOST_ROWS_IN_VIEW = 5_000


def table_view(
    table: SheetTable, values: TableValues, this_year: int
) -> dict[str, JsonValue]:
    """Give one table with its columns, numbers, rows and totals.

    The app draws it as it is, so nothing is worked out or written there.
    """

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
            else alone(values.totals[column.part_id], column.form),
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
            "id": row.part_id,
            "mark": color,
            "own_mark": row.mark is not None,
            "cells": [
                value(cell_shown(cell, column, this_year, False), cell, column.form)
                for cell, column in zip(cells, table.columns, strict=True)
            ],
        }
        for row, cells, color in zip(
            table.rows[:MOST_ROWS_IN_VIEW],
            values.rows[:MOST_ROWS_IN_VIEW],
            colors[:MOST_ROWS_IN_VIEW],
            strict=True,
        )
    ]
    return {
        "id": table.part_id,
        "name": table.name,
        "note": table.note,
        "columns": columns,
        "numbers": numbers,
        "marks": marks,
        "rows": rows,
        "rows_left": len(table.rows) - len(rows),
        "why_not": values.why_not,
    }
