"""Runs the formula program for each grid, and checks what it gives back."""

import asyncio
import json
import math
import re
import signal
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import cast

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.ports import (
    MOST_CELL_CHARS,
    MOST_GRID_COLUMNS,
    MOST_GRID_ROWS,
    CellError,
    Failure,
    FailureKind,
    Formula,
    Grid,
    WorkedOut,
)

CHILD = Path(__file__).with_name("child.py")

# 50,000 rows with a formula each took a quarter of a second, and 5,000 rows
# that each count a whole column one and a half. The program ends itself after
# the first. That also bounds the memory: formulas that each double a text
# filled 2 GB in 4.5 seconds, and nothing else on macOS would stop them. The
# second is for a program that never got as far as setting its own end.
_CALCULATION_SECONDS = 5
_PROGRAM_SECONDS = 10
_AT_A_TIME = 2
# How IronCalc ends the program when a formula nests too deep for it.
_CRASHES = {signal.SIGSEGV, signal.SIGBUS, signal.SIGABRT, signal.SIGILL}
_MOST_OUT = 200_000_000
_REASON_CHARACTERS = 200
_ERROR = re.compile(r"#[A-Z0-9/!?]{1,20}")
_SOURCE = "ironcalc_calculator"


class IronCalcCalculator:
    """Works out each grid in a program of its own. Satisfies SheetCalculator.

    `wall` is the words that go before the program's command to run it where
    it reaches no network and writes no file. The program gets nothing of this
    process's environment.
    """

    def __init__(self, wall: Sequence[str]) -> None:
        """Take the wall's words. An empty wall is for tests off a Mac."""
        # `-I` keeps the program from importing anything from the folder it is
        # started in or from the owner's own packages.
        self._argv = [
            *wall,
            sys.executable,
            "-I",
            str(CHILD),
            str(_CALCULATION_SECONDS),
            str(MOST_CELL_CHARS),
        ]
        self._turns = asyncio.Semaphore(_AT_A_TIME)

    async def work_out(self, grid: Grid) -> tuple[tuple[WorkedOut, ...], ...] | Failure:
        """Run the program on the grid, and put its answers in place."""
        if len(grid) > MOST_GRID_ROWS or any(
            len(row) > MOST_GRID_COLUMNS for row in grid
        ):
            return _failure("too_large", "This sheet is too large to work out.")
        if not any(isinstance(cell, Formula) for row in grid for cell in row):
            return cast(tuple[tuple[WorkedOut, ...], ...], grid)
        async with self._turns:
            ended = await run_own(
                self._argv,
                {},
                _PROGRAM_SECONDS,
                "The formula program",
                source=_SOURCE,
                stdin=json.dumps(grid, default=_formula_json).encode(),
                # The wall may close the folder the service itself stands in.
                cwd="/",
                most_out=_MOST_OUT,
            )
        return ended if isinstance(ended, Failure) else _with_answers(grid, ended)


def _formula_json(formula: Formula) -> dict[str, str]:
    return {"f": formula.text}


def _with_answers(
    grid: Grid, ended: ProcessEnd
) -> tuple[tuple[WorkedOut, ...], ...] | Failure:
    if ended.code == -signal.SIGALRM:
        return _failure("too_large", "This sheet takes too long to work out.")
    if -ended.code in _CRASHES:
        return _failure("invalid_input", "A formula in this sheet is too complex.")
    if ended.code != 0:
        return _broken(ended.error_line())
    try:
        answers = map(_answer, cast(list[object], json.loads(ended.out)))
        return tuple(tuple(_filled(row, answers)) for row in grid)
    except (ValueError, StopIteration, RuntimeError) as problem:
        return _broken(str(problem))


def _filled(
    row: tuple[object, ...], answers: Iterator[WorkedOut]
) -> Iterator[WorkedOut]:
    for cell in row:
        yield next(answers) if isinstance(cell, Formula) else cast(WorkedOut, cell)


def _answer(told: object) -> WorkedOut:
    match told:
        case {"e": str(code)} if _ERROR.fullmatch(code):
            return CellError(code)
        case float() if not math.isfinite(told):
            return CellError("#NUM!")
        case None | bool() | int() | float() | str():
            return told
        case _:
            raise ValueError("an answer that is no cell's value")


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)


def _broken(reason: str) -> Failure:
    return Failure(
        "unavailable",
        "none",
        "The sheet couldn't be worked out, because the formula program failed.",
        _SOURCE,
        detail={"reason": reason[:_REASON_CHARACTERS]},
    )
