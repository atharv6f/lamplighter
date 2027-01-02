"""The run ledger on the store's SQLite file."""

import json
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any, cast

from lamplighter.adapters.sqlite.transaction import read, write
from lamplighter.ports import (
    END_STATES,
    ArrivedMail,
    DeliverTo,
    Failure,
    JobSkip,
    MailMark,
    OccurrenceMode,
    OccurrenceRow,
    OccurrenceState,
    RowsQuery,
    SavedMailMark,
    canonical_json,
    check_move,
    check_tick_rows,
)

_SOURCE = "JobLedger/sqlite"
_COLUMNS = (
    "key, job_id, due_at, state, reason, mode, session_id, deliver_to,"
    " job_hash, job_json, claimed_at, ended_at, v, check_hash, wake_hash,"
    " on_this_mac, mail"
)


class SqliteJobLedger:
    """Keeps the run ledger in the store's occurrences, horizons and mail_marks tables.

    Satisfies JobLedger. It shares the connection that `open_database`
    gave, and runs each call as one transaction, so a tick's rows and
    horizons land together or not at all.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection

    async def horizons(self) -> Mapping[str, str] | Failure:
        """Give each job's horizon, by job id."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT job_id, at FROM horizons"
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else dict(rows)

    async def newest_due(self) -> Mapping[str, str] | Failure:
        """Give the newest `due_at` of each job id that has a row."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT job_id, max(due_at) FROM occurrences GROUP BY job_id"
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else dict(rows)

    async def record_tick(
        self,
        rows: Sequence[OccurrenceRow],
        horizons: Mapping[str, str],
        removed: Sequence[str],
        marks: Sequence[SavedMailMark] = (),
    ) -> None | Failure:
        """Write one tick's rows, horizons and marks, and remove the horizons named."""
        refused = check_tick_rows(rows, horizons, marks, _SOURCE)
        if refused is not None:
            return refused

        def body(connection: sqlite3.Connection) -> None:
            insert_occurrences(connection, rows)
            connection.executemany(
                "INSERT INTO horizons (job_id, at) VALUES (?, ?)"
                " ON CONFLICT (job_id) DO UPDATE SET at = excluded.at",
                list(horizons.items()),
            )
            connection.executemany(
                "DELETE FROM horizons WHERE job_id = ?",
                [(job_id,) for job_id in removed],
            )
            _save_marks(connection, marks)

        return write(self._connection, _SOURCE, body)

    async def mail_marks(self) -> Mapping[tuple[str, str], MailMark] | Failure:
        """Give each job's mark in each account, by job id and account."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT job_id, account, at, place FROM mail_marks"
            ).fetchall(),
        )
        if isinstance(rows, Failure):
            return rows
        return {(job, account): MailMark(at, place) for job, account, at, place in rows}

    async def unsettled(self) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that is `running` or `waiting`, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences"
                " WHERE state IN ('running', 'waiting') ORDER BY due_at, key"
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_row, rows))

    async def move(
        self, key: str, state: OccurrenceState, reason: str | None, at: str
    ) -> None | Failure:
        """Move a row to a new state, with its reason, and the time of an end state."""
        ended = state in END_STATES
        kept = None if state == "running" else reason

        def body(connection: sqlite3.Connection) -> None | Failure:
            found = connection.execute(
                "SELECT state FROM occurrences WHERE key = ?", (key,)
            ).fetchone()
            before = None if found is None else cast(OccurrenceState, found[0])
            refused = check_move(before, state, reason, at, _SOURCE)
            if refused is not None or before == state != "waiting":
                return refused
            connection.execute(
                "UPDATE occurrences SET state = ?, reason = ?, ended_at = ?"
                " WHERE key = ?",
                (state, kept, at if ended else None, key),
            )
            return None

        return write(self._connection, _SOURCE, body)

    async def rows(self, since: str, limit: int) -> tuple[OccurrenceRow, ...] | Failure:
        """Give the rows due at or after `since`, newest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences WHERE due_at >= ?"
                " ORDER BY due_at DESC, key LIMIT ?",
                (since, max(0, limit)),
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_row, rows))

    async def page(self, query: RowsQuery) -> tuple[OccurrenceRow, ...] | Failure:
        """Give one page of the rows the query keeps, newest first."""
        where, values = _filters(query)
        sql = (
            f"SELECT {_COLUMNS} FROM occurrences WHERE {where}"
            " ORDER BY due_at DESC, key DESC LIMIT ?"
        )
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                sql, (*values, max(0, query.limit))
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_row, rows))

    async def count(self) -> int | Failure:
        """Give how many rows the ledger holds."""
        found = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT count(*) FROM occurrences"
            ).fetchone(),
        )
        return found if isinstance(found, Failure) else int(found[0])

    async def due_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row due at or after `start` and before `end`, oldest first."""
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences WHERE due_at >= ? AND due_at < ?"
                " ORDER BY due_at, key",
                (start, end),
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_row, rows))

    async def ended_between(
        self, start: str, end: str
    ) -> tuple[OccurrenceRow, ...] | Failure:
        """Give every row that ended at or after `start` and before `end`, in order."""
        # No index: the rollout asks for the rows of one stage, and a scan
        # of the occurrences is quick. A row not ended has a null, which no
        # comparison takes.
        rows = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences"
                " WHERE ended_at >= ? AND ended_at < ? ORDER BY ended_at, key",
                (start, end),
            ).fetchall(),
        )
        return rows if isinstance(rows, Failure) else tuple(map(_row, rows))

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        """Give the row whose run is that session, or None for any other session."""
        # No index: the service asks once for each session and keeps the
        # answer, and a scan of the occurrences is quick.
        found = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences WHERE session_id = ?",
                (session_id,),
            ).fetchone(),
        )
        if isinstance(found, Failure) or found is None:
            return found
        return _row(found)

    async def newest_ok(self, job_id: str) -> OccurrenceRow | None | Failure:
        """Give the job's newest row that ended `ok`, or None when none did."""
        # The index on the job and its due time walks only its rows, newest first.
        found = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                f"SELECT {_COLUMNS} FROM occurrences WHERE job_id = ? AND state = 'ok'"
                " ORDER BY due_at DESC LIMIT 1",
                (job_id,),
            ).fetchone(),
        )
        if isinstance(found, Failure) or found is None:
            return found
        return _row(found)

    async def skips(self) -> tuple[JobSkip, ...] | Failure:
        """Give every due time you asked to skip, by job id, then due time."""
        found = read(
            self._connection,
            _SOURCE,
            lambda connection: connection.execute(
                "SELECT job_id, due_at FROM job_skips ORDER BY job_id, due_at"
            ).fetchall(),
        )
        if isinstance(found, Failure):
            return found
        return tuple(JobSkip(job_id=job_id, due_at=due_at) for job_id, due_at in found)


def _save_marks(connection: sqlite3.Connection, marks: Sequence[SavedMailMark]) -> None:
    for saved in marks:
        place = (saved.job_id, saved.account)
        connection.execute(
            "DELETE FROM mail_marks WHERE job_id = ? AND account = ?", place
        )
        if saved.mark is not None:
            connection.execute(
                "INSERT INTO mail_marks (job_id, account, at, place)"
                " VALUES (?, ?, ?, ?)",
                (*place, saved.mark.at, saved.mark.place),
            )


def insert_occurrences(
    connection: sqlite3.Connection, rows: Sequence[OccurrenceRow]
) -> None:
    """Write checked rows of the ledger inside a transaction the caller holds.

    A key already saved fails the insert, and the whole transaction with
    it, as `conflict`. Every writer of ledger rows in this package uses it.
    """
    connection.executemany(
        f"INSERT INTO occurrences ({_COLUMNS})"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [_values(row) for row in rows],
    )


def _values(row: OccurrenceRow) -> tuple[object, ...]:
    return (
        row.key,
        row.job_id,
        row.due_at,
        row.state,
        row.reason,
        row.mode,
        row.session_id,
        row.deliver_to,
        row.job_hash,
        row.job_json,
        row.claimed_at,
        row.ended_at,
        row.v,
        row.check_hash,
        row.wake_hash,
        int(row.on_this_mac),
        _mail_text(row.mail) if row.mail else None,
    )


def _mail_text(mail: tuple[ArrivedMail, ...]) -> str:
    return canonical_json(
        [{"account": m.account, "ids": list(m.ids), "more": m.more} for m in mail]
    )


def _mail_of(text: str | None) -> tuple[ArrivedMail, ...]:
    if text is None:
        return ()
    saved = cast(list[dict[str, Any]], json.loads(text))
    return tuple(
        ArrivedMail(each["account"], tuple(each["ids"]), each["more"]) for each in saved
    )


def _row(values: tuple[object, ...]) -> OccurrenceRow:
    return OccurrenceRow(
        key=cast(str, values[0]),
        job_id=cast(str, values[1]),
        due_at=cast(str, values[2]),
        state=cast(OccurrenceState, values[3]),
        reason=cast(str | None, values[4]),
        mode=cast(OccurrenceMode | None, values[5]),
        session_id=cast(str | None, values[6]),
        deliver_to=cast(DeliverTo, values[7]),
        job_hash=cast(str, values[8]),
        job_json=cast(str, values[9]),
        claimed_at=cast(str, values[10]),
        ended_at=cast(str | None, values[11]),
        v=cast(int, values[12]),
        check_hash=cast(str | None, values[13]),
        wake_hash=cast(str | None, values[14]),
        on_this_mac=values[15] == 1,
        mail=_mail_of(cast(str | None, values[16])),
    )


def _filters(query: RowsQuery) -> tuple[str, list[str]]:
    # The WHERE clause and its values. Every value is passed as a value,
    # never written into the text.
    clauses = ["1"]
    values: list[str] = []
    if query.job_id is not None:
        clauses.append("job_id = ?")
        values.append(query.job_id)
    if query.states is not None:
        clauses.append(f"state IN ({','.join('?' * len(query.states))})")
        values.extend(query.states)
    if query.start is not None:
        clauses.append("due_at >= ?")
        values.append(query.start)
    if query.end is not None:
        clauses.append("due_at < ?")
        values.append(query.end)
    if query.older_than is not None:
        due_at, key = query.older_than
        clauses.append("(due_at < ? OR (due_at = ? AND key < ?))")
        values.extend((due_at, due_at, key))
    if query.but_looks:
        # A job saved before checks existed has no such key, which reads as null too.
        clauses.append("json_extract(job_json, '$.watch') IS NULL")
    return " AND ".join(clauses), values
