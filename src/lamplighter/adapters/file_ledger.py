"""The book of experiments as one file of JSON lines, guarded by a lock beside it."""

import asyncio
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.jsonl_book import JsonlBook, RowForm
from lamplighter.ports import (
    ExperimentLedger,
    Failure,
    LedgerRow,
    read_row,
    refused_row,
    row_text,
)

_FORM = RowForm[LedgerRow](
    read=read_row,
    text=row_text,
    refused=refused_row,
    unreadable=lambda _line: "is not a row of this book",
    source="file_ledger",
)


class FileLedger(ExperimentLedger):
    """A book of experiments kept in one file.

    It reads no clock and makes no id: the caller fills both. Each append
    takes the lock, reads every row, checks the new one against them,
    writes it as one line and forces it to the drive. A last line with no
    newline is a row whole when it is JSON, and a torn row from a kill
    when it is not: a reader leaves a torn row out, and the next writer
    cuts it away.
    """

    def __init__(self, path: Path) -> None:
        """Keep the book at `path`, with its lock beside it."""
        self._book = JsonlBook(path, _FORM)

    async def append(self, row: LedgerRow) -> Failure | None:
        """Add the row unless a rule refuses it. A wait for the lock blocks no task."""
        return await asyncio.to_thread(self._book.append, row)

    async def rows(self) -> Sequence[LedgerRow] | Failure:
        """Give every row, leaving a torn last line out and the file as it is."""
        return await asyncio.to_thread(self._book.rows)
