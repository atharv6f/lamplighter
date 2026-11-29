"""The rollout ledger as one file of JSON lines, guarded by a lock beside it."""

import asyncio
from collections.abc import Sequence
from pathlib import Path

from lamplighter.adapters.jsonl_book import JsonlBook, RowForm
from lamplighter.ports import (
    Failure,
    RolloutLedger,
    RolloutRow,
    read_rollout_row,
    refused_rollout_row,
    rollout_row_text,
    unreadable_rollout_line,
)

_FORM = RowForm[RolloutRow](
    read=read_rollout_row,
    text=rollout_row_text,
    refused=refused_rollout_row,
    unreadable=unreadable_rollout_line,
    source="file_rollout_ledger",
)


class FileRolloutLedger(RolloutLedger):
    """The rollout ledger kept in one file, mode 0600.

    It reads no clock and makes no id: the caller fills both. The service
    and the commands append to the one file, and the lock makes each
    append's check and write one step, so of two moves that cannot both
    stand the second is refused.
    """

    def __init__(self, path: Path) -> None:
        """Keep the ledger at `path`, with its lock beside it, made on first use."""
        self._folder = path.parent
        self._book = JsonlBook(path, _FORM)

    async def append(self, row: RolloutRow) -> Failure | None:
        """Add the row unless a rule refuses it. A wait for the lock blocks no task."""
        return await asyncio.to_thread(self._append, row)

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        """Give every row, leaving a torn last line out and the file as it is."""
        return await asyncio.to_thread(self._rows)

    def _append(self, row: RolloutRow) -> Failure | None:
        return self._made() or self._book.append(row)

    def _rows(self) -> Sequence[RolloutRow] | Failure:
        return self._made() or self._book.rows()

    def _made(self) -> Failure | None:
        # The lock file sits in the folder, so even a read needs the folder:
        # a ledger never written to reads as no rows, not as a failure.
        try:
            self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"The folder {self._folder} cannot be made.",
                source=_FORM.source,
                detail={"os_error": error.strerror or str(error)},
            )
        return None
