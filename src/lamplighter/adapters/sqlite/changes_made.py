"""Reads the changes made in accounts from the effects table, newest first."""

import json
import sqlite3
from collections.abc import Sequence

from lamplighter.adapters.sqlite.private_sessions import (
    YOUR_ACTS,
    ever_private,
    private_now,
)
from lamplighter.adapters.sqlite.transaction import read
from lamplighter.ports import Failure, MadeChange

_SOURCE = "ChangesMade/sqlite"

# An effect settled as not having happened is "resolved" too.
_NEWEST = """
SELECT json_extract(x.action, '$.tool'), json_extract(x.action, '$.args')
FROM effects AS x
WHERE (
    x.state = 'done'
    OR x.state = 'resolved' AND json_extract(x.resolution, '$.happened') = 1
  )
  AND json_extract(x.action, '$.action_class') <> 'read'
  AND instr(json_extract(x.action, '$.tool'), '__') > 0
  AND substr(
    json_extract(x.action, '$.tool'), 1,
    instr(json_extract(x.action, '$.tool'), '__') - 1
  ) IN ({accounts})
  {seen}
ORDER BY x.effect_id DESC
LIMIT ?
"""


class SqliteChangesMade:
    """Reads the effects and the events of one store. Satisfies ChangesMade."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Read over the store's own connection."""
        self._connection = connection

    async def newest(
        self, accounts: Sequence[str], private: bool, limit: int
    ) -> tuple[MadeChange, ...] | Failure:
        """Give the newest changes made in these accounts."""
        seen = (
            ""
            if private
            else f"AND NOT {private_now('x.session_id')}"
            f" AND NOT {ever_private('x.session_id')}"
        )
        sql = YOUR_ACTS + _NEWEST.format(
            accounts=", ".join("?" for _ in accounts), seen=seen
        )
        rows = read(
            self._connection,
            _SOURCE,
            lambda c: c.execute(sql, (*accounts, limit)).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return tuple(MadeChange(tool, json.loads(args)) for tool, args in rows)
