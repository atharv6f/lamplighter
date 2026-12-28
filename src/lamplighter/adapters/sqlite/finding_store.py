"""What the looks of your checks found, in the store's SQLite file."""

import sqlite3
from collections.abc import Collection, Sequence

from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    Failure,
    Finding,
    SavedFinding,
    from_stored,
    read_saved_json,
    saved_json,
    to_plain,
)

_SOURCE = "FindingStore/sqlite"
_COLUMNS = "found, due_at, counted, told_at, dropped_at"
_WAITS = "told_at IS NULL AND dropped_at IS NULL"


class SqliteFindingStore:
    """Keeps findings in the `findings` table. Satisfies FindingStore."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read and write through `connection`."""
        self._connection = connection

    async def save(self, findings: Sequence[Finding]) -> None | Failure:
        """Keep each new finding of a job that is there."""

        def body(c: sqlite3.Connection) -> None:
            c.executemany(
                "INSERT INTO findings (finding_id, job_id, found_at, found, counted, v)"
                " SELECT ?, ?, ?, ?, 0, 1"
                " WHERE EXISTS (SELECT 1 FROM jobs WHERE job_id = ?)"
                " ON CONFLICT (finding_id) DO NOTHING",
                [
                    (one.id, one.job_id, one.found_at, _text(one), one.job_id)
                    for one in findings
                ],
            )

        return write(self._connection, _SOURCE, body)

    async def waiting(self) -> tuple[SavedFinding, ...] | Failure:
        """Give every finding you were not told yet, the oldest first."""
        return self._read(f"WHERE {_WAITS} ORDER BY found_at, finding_id", ())

    async def of_job(
        self, job_id: str, limit: int
    ) -> tuple[SavedFinding, ...] | Failure:
        """Give a check's newest findings, the newest first."""
        return self._read(
            "WHERE job_id = ? ORDER BY found_at DESC, finding_id DESC LIMIT ?",
            (job_id, limit),
        )

    async def make_due(
        self, ids: Collection[str], at: str, counted: bool
    ) -> None | Failure:
        """Note that the time to tell these came."""
        return self._mark(
            "due_at = ?, counted = ?", "due_at IS NULL", (at, int(counted)), ids
        )

    async def mark_told(self, ids: Collection[str], at: str) -> None | Failure:
        """Note that these stand in their chat."""
        return self._mark("told_at = ?", "due_at IS NOT NULL", (at,), ids)

    async def drop(self, ids: Collection[str], at: str) -> None | Failure:
        """Note that these are never told."""
        return self._mark("dropped_at = ?", "TRUE", (at,), ids)

    def _read(
        self, rest: str, values: tuple[object, ...]
    ) -> tuple[SavedFinding, ...] | Failure:
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(
                f"SELECT {_COLUMNS} FROM findings {rest}", values
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            SavedFinding(
                from_stored(Finding, read_saved_json(found)),
                due_at,
                bool(counted),
                told_at,
                dropped_at,
            )
            for found, due_at, counted, told_at, dropped_at in rows
        )

    def _mark(
        self, what: str, when: str, values: tuple[object, ...], ids: Collection[str]
    ) -> None | Failure:
        def body(c: sqlite3.Connection) -> None:
            c.executemany(
                f"UPDATE findings SET {what}"
                f" WHERE finding_id = ? AND {_WAITS} AND {when}",
                [(*values, one) for one in ids],
            )

        return write(self._connection, _SOURCE, body)


def _text(finding: Finding) -> str:
    return saved_json(to_plain(finding))
