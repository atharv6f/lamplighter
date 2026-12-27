"""Runs the workbook program for each file, and checks what it gives back."""

import asyncio
import math
import signal
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, get_args

from lamplighter.adapters.own_process import ProcessEnd, run_own
from lamplighter.adapters.wire_json import (
    Unreadable,
    as_object,
    list_or_empty,
    parse_object,
    text_in,
    whole_in,
)
from lamplighter.ports import (
    MOST_WORKBOOK_BYTES,
    MOST_WORKBOOK_CELLS,
    CellNote,
    Failure,
    FailureKind,
    NamedTable,
    NotCells,
    ReadCell,
    ReadTab,
    ReadWorkbook,
)

CHILD = Path(__file__).with_name("child.py")

_WORKBOOK_SECONDS = 60
# For a program that never got as far as setting its own end.
_PROGRAM_SECONDS = 70
# A file is a zip, and a small one can unpack to more than this Mac holds.
_MOST_UNPACKED = 200_000_000
_AT_A_TIME = 2
_MOST_OUT = 400_000_000
_REASON_CHARACTERS = 200
_NOT_CELLS = frozenset(get_args(NotCells.__value__))
_SOURCE = "openpyxl_workbooks"

_MESSAGES: dict[str, tuple[FailureKind, str]] = {
    "too_many_bytes": ("too_large", "This file is over 50 MB."),
    "too_many_cells": ("too_large", "This Excel file holds too much to open."),
    "locked": ("denied", "This Excel file needs a password."),
    "old": (
        "invalid_input",
        "This is an old kind of Excel file. Save it as .xlsx and add that.",
    ),
    "no_workbook": ("invalid_input", "This is no Excel file."),
    "damaged": ("invalid_input", "This Excel file is damaged and can't be opened."),
    "too_slow": ("invalid_input", "This Excel file took too long to open."),
}


class OpenpyxlReader:
    """Reads each workbook in a program of its own. Satisfies WorkbookReader.

    `wall` is the words that go before the program's command to run it where
    it reaches no network and writes no file. The program gets nothing of this
    process's environment, so there is no key in it to take.
    """

    def __init__(self, wall: Sequence[str]) -> None:
        """Take the wall's words. An empty wall is for tests off a Mac."""
        limits = (_WORKBOOK_SECONDS, MOST_WORKBOOK_CELLS, _MOST_UNPACKED)
        # `-I` keeps the program from importing anything from the folder it is
        # started in or from the owner's own packages.
        self._argv = [*wall, sys.executable, "-I", str(CHILD), *map(str, limits)]
        self._turns = asyncio.Semaphore(_AT_A_TIME)

    async def read(self, data: bytes) -> ReadWorkbook | Failure:
        """Run the program on the file, and give the cells it found."""
        if len(data) > MOST_WORKBOOK_BYTES:
            return _refused("too_many_bytes")
        async with self._turns:
            ended = await run_own(
                self._argv,
                {},
                _PROGRAM_SECONDS,
                "The workbook program",
                source=_SOURCE,
                stdin=data,
                # The wall may close the folder the service itself stands in.
                cwd="/",
                most_out=_MOST_OUT,
            )
        if isinstance(ended, Failure):
            return ended
        # A large file takes seconds, in which the service must do other things.
        return await asyncio.to_thread(_read, ended)


def _read(ended: ProcessEnd) -> ReadWorkbook | Failure:
    """Give the workbook or the problem in what the program wrote."""
    if ended.code == -signal.SIGALRM:
        return _refused("too_slow")
    if ended.code != 0:
        return _broken(ended.error_line())
    # The program opened bytes from outside, so what it says is not taken on
    # trust. `Unreadable` is a ValueError, and JSON made to nest without end
    # ends the parser with the last.
    try:
        told = parse_object(ended.out.decode())
        if "problem" in told:
            return _refused(text_in(told, "problem"))
        not_cells = list_or_empty(told["not_cells"])
        if not _NOT_CELLS.issuperset(not_cells):
            raise Unreadable("something no workbook holds")
        tabs = map(as_object, list_or_empty(told["tabs"]))
        return ReadWorkbook(tuple(map(_tab, tabs)), tuple(not_cells))
    except (ValueError, KeyError, TypeError, RecursionError) as problem:
        return _broken(str(problem))


def _tab(told: dict[str, Any]) -> ReadTab:
    return ReadTab(
        text_in(told, "name"),
        tuple(map(_cell, list_or_empty(told["cells"]))),
        tuple(map(_note, list_or_empty(told["notes"]))),
        tuple(map(_table, list_or_empty(told["tables"]))),
    )


def _cell(told: object) -> ReadCell:
    match told:
        case [
            int(row),
            int(column),
            (None | bool() | int() | float() | str()) as value,
            (None | str()) as formula,
            str(form),
            bool(is_day),
        ] if row > 0 and column > 0 and (not is_day or isinstance(value, str)):
            if isinstance(value, float) and not math.isfinite(value):
                value = None
            return ReadCell(row, column, value, formula, form, is_day)
        case _:
            raise Unreadable("a cell that is none")


def _note(told: object) -> CellNote:
    match told:
        case [int(row), int(column), str(text)]:
            return CellNote(row, column, text)
        case _:
            raise Unreadable("a note that is none")


def _table(told: object) -> NamedTable:
    table = as_object(told)
    return NamedTable(
        text_in(table, "name"),
        whole_in(table, "first_row"),
        whole_in(table, "last_row"),
        whole_in(table, "first_column"),
        tuple(map(str, list_or_empty(table["columns"]))),
    )


def _refused(problem: str) -> Failure:
    kind, message = _MESSAGES[problem]
    return Failure(kind, "none", message, _SOURCE, detail={"problem": problem})


def _broken(reason: str) -> Failure:
    return Failure(
        "unavailable",
        "none",
        "The Excel file couldn't be opened, because the program for it failed.",
        _SOURCE,
        detail={"problem": "program_failed", "reason": reason[:_REASON_CHARACTERS]},
    )
