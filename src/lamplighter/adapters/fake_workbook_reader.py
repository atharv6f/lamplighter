"""A workbook reader that knows only the made-up workbooks of the tests."""

import json

from lamplighter.ports import (
    MOST_WORKBOOK_BYTES,
    MOST_WORKBOOK_CELLS,
    Failure,
    FailureKind,
    ReadCell,
    ReadTab,
    ReadWorkbook,
)

# What a made-up workbook starts with, so a chat takes it for an Excel file.
_START = b"PK\x03\x04"
_SOURCE = "fake_workbook_reader"


def fake_workbook(*tabs: tuple[str, list[list[object]]]) -> bytes:
    """Give the bytes of a workbook with these tabs, each a name and its rows.

    A text that starts with = is a formula with no answer.
    """
    return _START + json.dumps(tabs).encode()


class FakeWorkbookReader:
    """Reads what `fake_workbook` wrote. Satisfies WorkbookReader."""

    async def read(self, data: bytes) -> ReadWorkbook | Failure:
        """Give every cell that holds something."""
        if len(data) > MOST_WORKBOOK_BYTES:
            return _failure("too_large", "This file is over 50 MB.")
        try:
            tabs = json.loads(data.removeprefix(_START))
        except ValueError:
            return _failure("invalid_input", "This Excel file is damaged.")
        read = tuple(
            ReadTab(
                name,
                tuple(
                    _cell(at_row, at_column, value)
                    for at_row, row in enumerate(rows, 1)
                    for at_column, value in enumerate(row, 1)
                    if value is not None
                ),
            )
            for name, rows in tabs
        )
        if sum(len(tab.cells) for tab in read) > MOST_WORKBOOK_CELLS:
            return _failure("too_large", "This Excel file holds too much to open.")
        return ReadWorkbook(read)


def _cell(row: int, column: int, value: bool | int | float | str) -> ReadCell:
    if isinstance(value, str) and value.startswith("="):
        return ReadCell(row, column, None, value, "General")
    return ReadCell(row, column, value, None, "General")


def _failure(kind: FailureKind, message: str) -> Failure:
    return Failure(kind, "none", message, _SOURCE)
