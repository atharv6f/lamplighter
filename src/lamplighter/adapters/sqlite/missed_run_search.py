"""Finds the times a job did not run, by one scan of the job ledger."""

import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.casefold import add_casefold, holds_every
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import Failure, FoundMissed

_SOURCE = "MissedRunSearch/sqlite"

# The job's privacy is read from the job as the row saved it, so a job
# made private later does not change what an old time showed.
_MISSED = """
SELECT key, job_id, due_at, reason, json_extract(job_json, '$.private')
FROM occurrences
WHERE state IN ('skipped', 'refused') {holds}
ORDER BY due_at DESC, key DESC
LIMIT ?
"""


class SqliteMissedRunSearch:
    """Reads the job ledger's rows to find words. Satisfies MissedRunSearch."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read through `connection`, which gains the fold it needs."""
        add_casefold(connection)
        self._connection = connection

    async def missed(
        self, words: Sequence[str], limit: int
    ) -> tuple[FoundMissed, ...] | Failure:
        """Give the times a job did not run whose job's name holds every word."""
        sql = _MISSED.format(holds=holds_every("job_id", len(words)))
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(sql, (*words, limit)).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(
            FoundMissed(
                key=key,
                job_id=job_id,
                due_at=due_at,
                reason=reason,
                private=private == 1,
            )
            for key, job_id, due_at, reason, private in rows
        )
