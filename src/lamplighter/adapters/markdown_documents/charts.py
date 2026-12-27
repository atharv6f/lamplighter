"""A chart as a block of text, and as the points it shows."""

import csv
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import cast

from lamplighter.ports import JsonObject, JsonValue

CHART_TYPES = ("line", "bar")
# More lines than this in one chart can't be told apart by their colors.
MOST_SERIES = 4
_NUMBER = re.compile(r"-?[0-9]{1,15}(?:\.[0-9]{1,15})?")
# No row that can be drawn is near this long, and Python's reader stops at one
# far longer.
_LONGEST_LINE = 2_000


@dataclass(frozen=True, slots=True)
class BrokenChart:
    """A chart block that can't be drawn, with what is wrong in it."""

    problems: tuple[str, ...]


def read_chart(text: str) -> JsonObject | BrokenChart:
    """Give what the block shows: its type, title, column names and rows.

    The first row gives the names. Each other row is a name and a number for
    each column after the first.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    fields: dict[str, str] = {}
    while lines and (found := re.match(r"(type|title):\s*(.*)", lines[0])):
        fields[found[1]] = found[2]
        lines.pop(0)
    if any(len(line) > _LONGEST_LINE for line in lines):
        return BrokenChart(("A line of it is too long to draw.",))
    rows = [_cells(line) for line in lines]
    columns = rows.pop(0) if rows else []
    problems = _problems(fields.get("type"), columns, rows)
    if problems:
        return BrokenChart(tuple(problems))
    shown: list[JsonValue] = [
        [row[0], *(_number(cell) for cell in row[1:])] for row in rows
    ]
    return {
        "type": fields["type"],
        "title": fields.get("title", ""),
        "columns": list[JsonValue](columns),
        "rows": shown,
    }


def _cells(line: str) -> list[str]:
    (row,) = csv.reader([line], skipinitialspace=True)
    return [cell.strip() for cell in row]


def _number(cell: str) -> int | float:
    return float(cell) if "." in cell else int(cell)


def _problems(
    kind: str | None, columns: Sequence[str], rows: Sequence[Sequence[str]]
) -> list[str]:
    found: list[str] = []
    if kind not in CHART_TYPES:
        found.append("Its first line must be `type: line` or `type: bar`.")
    if not rows:
        found.append("It has no rows. Each row is a name, a comma and a number.")
        return found
    # A year could be a name or the first number, so it is not guessed.
    if number := next((each for each in columns[1:] if _NUMBER.fullmatch(each)), None):
        found.append(
            "The first line after the title must name the columns, such as"
            f' `Day, Visitors`. "{number}" is a number: write a name with a word in'
            f" it, such as `in {number}`."
        )
    if not 2 <= len(columns) <= MOST_SERIES + 1:
        found.append(f"It must have a name and 1 to {MOST_SERIES} numbers in a row.")
        return found
    for row in rows:
        if len(row) != len(columns):
            found.append(
                f'The row "{", ".join(row)}" must have {len(columns)} places with'
                " commas between them. A number has no comma inside."
            )
        elif wrong := [cell for cell in row[1:] if not _NUMBER.fullmatch(cell)]:
            found.append(
                f'In the row "{", ".join(row)}", "{wrong[0]}" must be a plain number,'
                " with no unit."
            )
    return found


def chart_text(body: JsonObject) -> str:
    """Give the block's text for a chart that was read."""
    lines = [f"type: {body['type']}"]
    if body["title"]:
        lines.append(f"title: {body['title']}")
    columns = cast(Sequence[str], body["columns"])
    lines.append(_row(columns))
    lines += [
        _row([_cell(cell) for cell in cast(Sequence[JsonValue], row)])
        for row in cast(Sequence[JsonValue], body["rows"])
    ]
    return "\n".join(lines)


def _cell(value: JsonValue) -> str:
    # Python writes a very small number as 5e-05, which is no plain number.
    return f"{Decimal(repr(value)):f}" if isinstance(value, float) else str(value)


def _row(cells: Sequence[str]) -> str:
    return ", ".join(_quoted(cell) for cell in cells)


def _quoted(cell: str) -> str:
    if "," not in cell and '"' not in cell:
        return cell
    return '"' + cell.replace('"', '""') + '"'
