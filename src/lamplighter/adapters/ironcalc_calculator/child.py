"""The program that works out the formulas of one sheet, and ends.

It is run by its path, never imported by the harness, because a formula that
nests too deep ends the whole program IronCalc runs in. The grid comes on
standard input as JSON, a formula as `{"f": "=B2*C2"}`. The answers go to
standard output in the order of the formulas, an error as `{"e": "#DIV/0!"}`.
It imports nothing of the harness, to start quickly.
"""

import json
import signal
import sys
from typing import Any

import ironcalc


def filled_in(rows: list[list[Any]]) -> tuple[ironcalc.Model, list[tuple[int, int]]]:
    """Give IronCalc's own copy of the grid, and where the formulas are."""
    # The zone is only for formulas that ask for the time, and none here does.
    model = ironcalc.create("sheet", "en", "UTC", "en")
    formulas: list[tuple[int, int]] = []
    for row, cells in enumerate(rows, 1):
        for column, cell in enumerate(cells, 1):
            match cell:
                case None:
                    continue
                case bool():
                    model.update_cell_with_bool(0, row, column, cell)
                case int() | float():
                    model.update_cell_with_number(0, row, column, cell)
                case str():
                    model.update_cell_with_text(0, row, column, cell)
                case _:
                    model.update_cell_with_formula(0, row, column, cell["f"])
                    formulas.append((row, column))
    return model, formulas


def answer_at(model: ironcalc.Model, row: int, column: int, most_chars: int) -> Any:
    """Give what the formula there comes to."""
    value = model.get_cell_value(0, row, column)
    if model.get_cell_type(0, row, column) == ironcalc.CellType.ErrorValue:
        return {"e": value}
    if isinstance(value, str) and len(value) > most_chars:
        return {"e": "#VALUE!"}
    return value


def main() -> None:
    """Read the grid, and write the answers."""
    seconds, most_chars = map(int, sys.argv[1:])
    # The system ends the program then, also in the middle of a formula.
    signal.alarm(seconds)
    model, formulas = filled_in(json.load(sys.stdin))
    model.evaluate()
    answers = [answer_at(model, row, column, most_chars) for row, column in formulas]
    json.dump(answers, sys.stdout)


if __name__ == "__main__":
    main()
