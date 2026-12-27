"""Gives a sheet as the app shows it: every value as you read it."""

from lamplighter.core.sheet import AMOUNTS, CellForm, SheetTable
from lamplighter.core.sheet_shown import shown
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

    def value(worked: WorkedOut, form: CellForm, sign: bool) -> dict[str, JsonValue]:
        said: dict[str, JsonValue] = {"text": shown(worked, form, this_year, sign)}
        if isinstance(worked, CellError):
            said["wrong"] = True
        elif form.type == "date" and isinstance(worked, str):
            # A field for a day takes it in this form only.
            said["day"] = worked
        return said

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
            else value(values.totals[column.part_id], column.form, True),
        }
        for column in table.columns
    ]
    numbers: list[JsonValue] = [
        {
            "id": number.part_id,
            "name": number.name,
            "value": value(values.numbers[number.part_id], number.form, True),
        }
        for number in table.numbers
    ]
    forms = [column.form for column in table.columns]
    rows: list[JsonValue] = [
        {
            "id": row.part_id,
            "cells": [
                value(cell, form, False)
                for cell, form in zip(cells, forms, strict=True)
            ],
        }
        for row, cells in zip(
            table.rows[:MOST_ROWS_IN_VIEW],
            values.rows[:MOST_ROWS_IN_VIEW],
            strict=True,
        )
    ]
    return {
        "id": table.part_id,
        "name": table.name,
        "note": table.note,
        "columns": columns,
        "numbers": numbers,
        "rows": rows,
        "rows_left": len(table.rows) - len(rows),
    }
